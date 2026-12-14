#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-7F SP7F 128x128 hardware UART session.

Only controls the FPGA. TV-FISTA reconstruction remains in the AX7020 PL.
"""
from __future__ import annotations

import hashlib
import struct
import time
from typing import Any, Callable

from .stage5a_link_test import make_packet, read_packet, unpack_packet
from .image_pipeline import Dataset, N_MEAS, N_PIXELS, MASK_SHA256, psnr_q11

BAUD = 1_000_000
CLK_HZ = 50_000_000
OUTER_ITERS = 40
TV_INNER_ITERS = 35

STATUS = 0x10
STATUS_RESP = 0x11
RESET = 0x48
RESET_ACK = 0x49
LOAD = 0x40
LOAD_ACK = 0x41
START = 0x42
START_ACK = 0x43
GET_STATE = 0x44
STATE = 0x45
READ = 0x46
READ_RESP = 0x47
CAPS = 0x5A
CAPS_RESP = 0x5B
ERROR = 0x7F

CAPS_PREFIX = b"SP7F" + bytes((1, 128, 128)) + struct.pack("<HH", N_MEAS, N_PIXELS)


class UserCancelled(Exception):
    """Raised when the operator cancels a board session."""


def request(ser, packet_type: int, seq: int, payload: bytes, expected_type: int, timeout: float = 5.0) -> bytes:
    packet = make_packet(packet_type, seq, payload)
    sent = ser.write(packet)
    if sent != len(packet):
        raise IOError(f"UART short write: {sent}/{len(packet)} bytes")
    ser.flush()
    response = read_packet(ser, timeout=timeout)
    response_type, response_seq, response_payload = unpack_packet(response)
    if response_type == ERROR:
        if len(response_payload) != 2:
            raise RuntimeError("Malformed FPGA ERROR response")
        raise RuntimeError(
            f"FPGA rejected command 0x{response_payload[0]:02X}; reason={response_payload[1]}"
        )
    if response_seq != seq:
        raise RuntimeError(f"UART sequence mismatch: sent {seq:04X}, received {response_seq:04X}")
    if response_type != expected_type:
        raise RuntimeError(
            f"UART response mismatch: expected 0x{expected_type:02X}, got 0x{response_type:02X}"
        )
    return response_payload


def decode_state(payload: bytes) -> dict[str, Any]:
    if len(payload) != 12:
        raise ValueError(f"Stage-7F STATE payload must be 12 bytes, got {len(payload)}")
    flags, outer_index, loaded, cycles, crc_errors, _reserved = struct.unpack("<BBHIHH", payload)
    done = bool(flags & 0x04)
    return {
        "ready": bool(flags & 0x01),
        "busy": bool(flags & 0x02),
        "done": done,
        "range_error": bool(flags & 0x08),
        "protocol_error": bool(flags & 0x10),
        "outer_index": outer_index,
        "completed_outer_iterations": outer_index + 1 if done else None,
        "loaded": loaded,
        "compute_cycles": cycles,
        "uart_crc_errors": crc_errors,
    }


def verify_firmware(ser, baud: int = BAUD, seq_start: int = 0x7000) -> tuple[int, int]:
    """Verify SP7F identity first, then verify the UART baud rate."""
    seq = seq_start
    capability = request(ser, CAPS, seq, b"", CAPS_RESP)
    seq = (seq + 1) & 0xFFFF
    if len(capability) != 12 or capability[:11] != CAPS_PREFIX or capability[11] != OUTER_ITERS:
        raise RuntimeError(
            "当前 FPGA 固件不是 Stage-7F SP7F v1 128x128/4096测量/16384像素/40轮版本；"
            f"收到能力字段：{capability.hex(' ')}"
        )
    status = request(ser, STATUS, seq, b"", STATUS_RESP)
    if len(status) != 4:
        raise RuntimeError(f"GET_STATUS 响应长度错误：{len(status)}")
    reported_baud, = struct.unpack("<I", status)
    if reported_baud != baud:
        raise RuntimeError(f"FPGA UART 波特率为 {reported_baud}，PC 设置为 {baud}")
    return reported_baud, (seq + 1) & 0xFFFF


def ping_board(ser, baud: int = BAUD) -> dict[str, Any]:
    actual_baud, _ = verify_firmware(ser, baud)
    return {"ping": True, "baud": actual_baud, "firmware": "SP7F v1", "dimensions": "128x128"}


def load_chunks(words: list[int]):
    if len(words) != N_MEAS:
        raise ValueError(f"Stage-7F requires exactly {N_MEAS} measurements")
    words_per_chunk = 63
    chunk_count = 66
    for index in range(chunk_count):
        values = words[index * words_per_chunk : (index + 1) * words_per_chunk]
        expected_size = 1 if index == 65 else 63
        if len(values) != expected_size:
            raise AssertionError(f"LOAD chunk {index} has {len(values)} words; expected {expected_size}")
        payload = bytes((index,)) + struct.pack("<" + "I" * len(values), *values)
        if len(payload) > 256:
            raise AssertionError("LOAD payload exceeds the 256-byte UART frame limit")
        yield index, payload, len(values)


def run_board_session(
    ser,
    dataset: Dataset,
    baud: int = BAUD,
    compute_timeout: float = 90.0,
    progress: Callable[[str, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Run one complete 128x128 40x35 reconstruction on the real AX7020."""
    def report(message: str, percent: int) -> None:
        if progress:
            progress(message, max(0, min(100, int(percent))))

    def check_cancelled() -> None:
        if cancelled and cancelled():
            raise UserCancelled("用户取消了任务；下次运行将先复位 FPGA 计算核心")

    seq = 0x7000

    def send(packet_type: int, payload: bytes, expected_type: int, timeout: float = 5.0) -> bytes:
        nonlocal seq
        check_cancelled()
        body = request(ser, packet_type, seq, payload, expected_type, timeout=timeout)
        seq = (seq + 1) & 0xFFFF
        return body

    session_start = time.monotonic()
    if hasattr(ser, "reset_input_buffer"):
        ser.reset_input_buffer()

    report("查询并核验 SP7F 固件能力", 2)
    capability = send(CAPS, b"", CAPS_RESP)
    if len(capability) != 12 or capability[:11] != CAPS_PREFIX or capability[11] != OUTER_ITERS:
        raise RuntimeError(
            "固件能力不匹配：拒绝向非 Stage-7F 固件发送 4096 个测量值；"
            f"收到 {capability.hex(' ')}"
        )

    status = send(STATUS, b"", STATUS_RESP)
    if len(status) != 4:
        raise RuntimeError(f"GET_STATUS 响应长度错误：{len(status)}")
    actual_baud, = struct.unpack("<I", status)
    if actual_baud != baud:
        raise RuntimeError(f"FPGA UART 波特率 {actual_baud} 与 PC 设置 {baud} 不一致")
    report(f"SP7F v1 固件确认；UART={actual_baud:,} bps，8N1", 4)

    reset_ack = send(RESET, b"", RESET_ACK)
    if reset_ack != b"\x00":
        raise RuntimeError(f"计算核心 RESET 应答错误：{reset_ack.hex()}")
    report("计算核心已软复位，开始加载 4096 个测量值", 5)

    load_start = time.monotonic()
    for index, payload, word_count in load_chunks(dataset.words):
        ack = send(LOAD, payload, LOAD_ACK)
        if len(ack) != 4:
            raise RuntimeError(f"LOAD[{index}] ACK 长度错误：{len(ack)}")
        ack_index, loaded_count, error_code = struct.unpack("<BHB", ack)
        expected_loaded = min((index + 1) * 63, N_MEAS)
        if (ack_index, loaded_count, error_code) != (index, expected_loaded, 0):
            raise RuntimeError(
                f"LOAD[{index}] ACK 不匹配：收到 {(ack_index, loaded_count, error_code)}，"
                f"预期 {(index, expected_loaded, 0)}"
            )
        if index in (0, 15, 31, 47, 63, 65):
            report(f"测量数据加载 {loaded_count}/{N_MEAS}（{index + 1}/66 包）", 5 + int((index + 1) / 66 * 19))
    load_elapsed = time.monotonic() - load_start

    state = decode_state(send(GET_STATE, b"", STATE))
    if not state["ready"] or state["loaded"] != N_MEAS:
        raise RuntimeError(f"4096 个测量值未完整装载：{state}")
    if state["range_error"] or state["protocol_error"]:
        raise RuntimeError(f"FPGA 装载后状态错误：{state}")

    report("4096/4096 测量值已装载并通过 CRC ACK，启动 PL TV-FISTA", 26)
    compute_start = time.monotonic()
    start_ack = send(START, b"", START_ACK)
    if start_ack != b"\x00":
        raise RuntimeError(f"START ACK 错误：{start_ack.hex()}")

    last_index = -1
    while True:
        check_cancelled()
        state = decode_state(send(GET_STATE, b"", STATE))
        if state["range_error"] or state["protocol_error"]:
            raise RuntimeError(f"FPGA 算法/协议状态错误：{state}")
        if state["uart_crc_errors"] != 0:
            raise RuntimeError(f"FPGA 检测到 UART CRC 错误：{state['uart_crc_errors']}")
        if state["done"]:
            break
        elapsed = time.monotonic() - compute_start
        if elapsed > compute_timeout:
            raise TimeoutError(f"FPGA 超过 {compute_timeout:.1f}s 未完成；最后状态={state}")
        index = state["outer_index"]
        if index != last_index and (index % 5 == 0):
            percent = 27 + int((index + 1) / OUTER_ITERS * 53)
            report(
                f"FPGA PL 正在计算：外迭代 {index + 1}/{OUTER_ITERS}，"
                f"周期 {state['compute_cycles']:,}",
                percent,
            )
            last_index = index
        time.sleep(0.15)

    compute_elapsed = time.monotonic() - compute_start
    if state["completed_outer_iterations"] != OUTER_ITERS or state["outer_index"] != 39:
        raise RuntimeError(f"FPGA 未完成规定的 40 轮迭代：{state}")
    report(f"FPGA 已完成 40×35 轮计算，共 {state['compute_cycles']:,} 周期，开始回读", 82)

    read_start = time.monotonic()
    raw = bytearray()
    for index in range(128):
        response = send(READ, bytes((index,)), READ_RESP)
        if len(response) != 256:
            raise RuntimeError(f"READ[{index}] 返回 {len(response)} 字节，预期 256")
        raw.extend(response)
        if index in (0, 31, 63, 95, 127):
            report(f"回读 FPGA 像素 {min((index + 1) * 128, N_PIXELS)}/{N_PIXELS}", 82 + int((index + 1) / 128 * 16))
    read_elapsed = time.monotonic() - read_start

    if len(raw) != N_PIXELS * 2:
        raise RuntimeError(f"回读长度错误：{len(raw)} bytes，预期 {N_PIXELS * 2}")
    pixels = list(struct.unpack("<" + "H" * N_PIXELS, raw))
    if any(value > 0xFFFF for value in pixels):
        raise RuntimeError("Invalid 16-bit pixel data")

    mismatch_indices: list[int] = []
    if dataset.golden is not None:
        mismatch_indices = [
            index for index, (actual, expected) in enumerate(zip(pixels, dataset.golden))
            if actual != expected
        ]

    psnr_value = None
    if dataset.image_u8 is not None:
        psnr_value = psnr_q11(dataset.image_u8, pixels)

    total_elapsed = time.monotonic() - session_start
    report_dict: dict[str, Any] = {
        "stage": "7F-GUI",
        "firmware": "SP7F v1",
        "validation": "real AX7020 UART readback; TV-FISTA executed in FPGA PL",
        "dataset": dataset.label,
        "source_kind": dataset.kind,
        "source_path": dataset.source_path,
        "pixel_size": [128, 128],
        "measurement_count": N_MEAS,
        "pixel_count": N_PIXELS,
        "outer_iterations": OUTER_ITERS,
        "completed_outer_iterations": state["completed_outer_iterations"],
        "tv_inner_steps": TV_INNER_ITERS,
        "measurement_scale": "signed S32.F11",
        "transform": "natural Sylvester FWHT16384, arithmetic >>>7, fixed Stage-7F mask",
        "mask_sha256": MASK_SHA256,
        "FPGA_clock_hz": CLK_HZ,
        "final_state": state,
        "compute_cycles": state["compute_cycles"],
        "core_time_50mhz_s": state["compute_cycles"] / CLK_HZ,
        "load_time_s": load_elapsed,
        "compute_wall_s": compute_elapsed,
        "read_time_s": read_elapsed,
        "total_session_time_s": total_elapsed,
        "golden_available": dataset.golden is not None,
        "golden_matched_pixels": (N_PIXELS - len(mismatch_indices)) if dataset.golden is not None else None,
        "golden_mismatch_count": len(mismatch_indices) if dataset.golden is not None else None,
        "golden_bit_exact": (len(mismatch_indices) == 0) if dataset.golden is not None else None,
        "psnr_db": psnr_value,
        "pixel_min": min(pixels),
        "pixel_max": max(pixels),
        "pixel_sum": sum(pixels),
        "output_sha256": hashlib.sha256(bytes(raw)).hexdigest(),
        "board_success": True,
        "all_pass": (len(mismatch_indices) == 0) if dataset.golden is not None else True,
        "physical_optical_measurements": False if dataset.kind in ("builtin", "user_image") else "not authenticated by software",
        "provenance": dataset.provenance,
        "note": "Input measurements were prepared on the PC; the 40x35 TV-FISTA reconstruction was executed in FPGA PL. A file-format match does not prove physical optical acquisition.",
    }
    report("FPGA 128×128 灰度重建完成", 100)
    return {"raw": bytes(raw), "pixels": pixels, "report": report_dict}


def save_board_result_images(result: dict[str, Any], target) -> None:
    """Write PGM/PNG board output files in the supplied evidence directory."""
    from pathlib import Path
    from PIL import Image
    from .image_pipeline import pixels_q11_to_u8
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    image = pixels_q11_to_u8(result["pixels"])
    pgm = target / "fpga_reconstruction.pgm"
    pgm.write_bytes(b"P5\n128 128\n255\n" + image.tobytes())
    Image.fromarray(image, mode="L").save(target / "fpga_reconstruction.png")
