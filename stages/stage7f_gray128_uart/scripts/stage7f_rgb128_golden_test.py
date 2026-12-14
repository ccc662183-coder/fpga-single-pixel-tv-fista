#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-7F true 128x128 RGB golden-vector hardware test.

Uses one persistent UART session and the existing Stage-7F bitstream.
R, G, and B are three channels from ONE common 128x128 RGB source image.
Each channel is independently loaded, reconstructed by the same FPGA core,
read back, and compared bit-exactly against the Stage-7A Q5.11 software golden.
No RTL or bitstream changes are made.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import time
from datetime import datetime
from pathlib import Path

from stage7f_board_run import (
    PROJECT, CAPS, CAPS_RESP, CAPS_PREFIX, STATUS, STATUS_RESP,
    RESET, RESET_ACK, LOAD, LOAD_ACK, START, START_ACK,
    GET_STATE, STATE, READ, READ_RESP, N_MEAS, N_PIXELS, READ_CHUNKS,
    chunks, decode_state, request, write_results,
)

DATA = PROJECT / "data" / "rgb128_reference"
CHANNELS = ("R", "G", "B")
MASK_FILE = DATA / "mask_16384_rowmajor.mem"
EXPECTED_MASK_SHA256 = "382186f5d9068e662f224b6b8bb82f09b61b75bdf6cd899637d8f32fe5c495b4"

def read_hex(path: Path, count: int, bits: int) -> list[int]:
    values = [int(token, 16) for token in path.read_text(encoding="ascii").split()]
    if len(values) != count:
        raise ValueError(f"{path.name}: {len(values)} words, expected {count}")
    if any(value < 0 or value >= (1 << bits) for value in values):
        raise ValueError(f"{path.name}: value outside unsigned {bits}-bit range")
    return values

def load_channel(channel: str) -> tuple[list[int], list[int]]:
    if channel not in CHANNELS:
        raise ValueError(f"Unknown channel: {channel}")
    measurements = read_hex(DATA / f"{channel}_measurements_s32_q11.mem", N_MEAS, 32)
    golden = read_hex(DATA / f"{channel}_expected_final_s16_q11.mem", N_PIXELS, 16)
    # Stage-7F output contract is clipped Q5.11 [0, 2048].
    if min(golden) < 0 or max(golden) > 2048:
        raise ValueError(f"{channel}: golden pixels outside Stage-7F output range [0,2048]")
    return measurements, golden

def self_test() -> None:
    mask_bytes = MASK_FILE.read_bytes()
    digest = hashlib.sha256(mask_bytes).hexdigest()
    if digest != EXPECTED_MASK_SHA256:
        raise RuntimeError(f"Mask hash mismatch: {digest}")
    mask = [int(x) for x in mask_bytes.decode("ascii").split()]
    if len(mask) != N_PIXELS or sum(mask) != N_MEAS or any(x not in (0, 1) for x in mask):
        raise RuntimeError("Mask must contain 16384 bits with exactly 4096 selected")
    for channel in CHANNELS:
        words, golden = load_channel(channel)
        roundtrip = []
        chunk_count = 0
        for idx, payload, sl in chunks(words):
            if len(payload) > 256:
                raise RuntimeError(f"{channel}: LOAD payload too large")
            roundtrip.extend(struct.unpack("<" + "I" * len(sl), payload[1:]))
            chunk_count += 1
        if roundtrip != words or chunk_count != 66 or len(golden) != N_PIXELS:
            raise RuntimeError(f"{channel}: vector/chunk regression failed")
        print(f"PASS: {channel} channel 4096 measurements / 66 LOAD packets / 16384 golden pixels")
    # R is intentionally identical to the already board-verified Stage-7F rgb_r regression.
    old_r = read_hex(PROJECT / "data" / "rgb_r_meas.mem", N_MEAS, 32)
    old_rg = read_hex(DATA / "R_measurements_s32_q11.mem", N_MEAS, 32)
    old_golden = read_hex(PROJECT / "data" / "rgb_r_expected_final.mem", N_PIXELS, 16)
    new_golden = read_hex(DATA / "R_expected_final_s16_q11.mem", N_PIXELS, 16)
    if old_r != old_rg or old_golden != new_golden:
        raise RuntimeError("R channel no longer matches the frozen Stage-7F rgb_r regression")
    print("PASS: R channel matches the previously board-verified Stage-7F rgb_r vector exactly")
    print(f"PASS: frozen 128x128 mask SHA256={digest}")
    print("ALL TESTS PASSED: Stage-7F true RGB golden vectors (NO FPGA contacted)")

def run_channel(ser, channel: str, seq_box: list[int], out_dir: Path, timeout: float) -> dict:
    def q(typ: int, payload: bytes, reply_type: int, reply_timeout: float = 5.0) -> bytes:
        seq = seq_box[0]
        result = request(ser, typ, seq, payload, reply_type, timeout=reply_timeout)
        seq_box[0] = (seq + 1) & 0xFFFF
        return result

    words, golden = load_channel(channel)
    t0 = time.monotonic()

    if q(RESET, b"", RESET_ACK) != b"\x00":
        raise RuntimeError(f"{channel}: compute-core RESET ACK invalid")
    clean = decode_state(q(GET_STATE, b"", STATE))
    if clean["loaded"] != 0 or clean["done"] or clean["busy"]:
        raise RuntimeError(f"{channel}: core did not reset cleanly: {clean}")
    print(f"[{channel}] PASS: core reset; UART session remains open")

    t_load = time.monotonic()
    for idx, payload, _ in chunks(words):
        ack = q(LOAD, payload, LOAD_ACK)
        if len(ack) != 4:
            raise RuntimeError(f"{channel}: LOAD {idx} ACK length invalid")
        ack_idx, loaded, err = struct.unpack("<BHB", ack)
        expected = min((idx + 1) * 63, N_MEAS)
        if (ack_idx, loaded, err) != (idx, expected, 0):
            raise RuntimeError(
                f"{channel}: LOAD ACK mismatch got={(ack_idx, loaded, err)} "
                f"expected={(idx, expected, 0)}"
            )
        if idx in (0, 16, 32, 48, 64, 65):
            print(f"[{channel}] LOAD: {loaded}/{N_MEAS} words acknowledged")
    upload_s = time.monotonic() - t_load

    state = decode_state(q(GET_STATE, b"", STATE))
    if not state["ready"] or state["loaded"] != N_MEAS or state["range_error"] or state["protocol_error"]:
        raise RuntimeError(f"{channel}: core not ready after LOAD: {state}")
    if q(START, b"", START_ACK) != b"\x00":
        raise RuntimeError(f"{channel}: START ACK invalid")

    t_compute = time.monotonic()
    last_print = -1
    while True:
        state = decode_state(q(GET_STATE, b"", STATE))
        if state["range_error"] or state["protocol_error"]:
            raise RuntimeError(f"{channel}: FPGA numerical/protocol error: {state}")
        if state["done"]:
            break
        if time.monotonic() - t_compute > timeout:
            raise TimeoutError(f"{channel}: compute timeout; last state={state}")
        index = state["outer_index"]
        if index != last_print and index % 5 == 0:
            print(f"[{channel}] FPGA computing outer index {index}, cycles={state['compute_cycles']:,}")
            last_print = index
        time.sleep(0.2)
    compute_wall_s = time.monotonic() - t_compute

    if state["completed_outer_iterations"] != 40:
        raise RuntimeError(f"{channel}: expected 40 outer iterations, got {state}")
    print(f"[{channel}] PASS: 40 rounds done, {state['compute_cycles']:,} core cycles")

    t_read = time.monotonic()
    raw = bytearray()
    for idx in range(READ_CHUNKS):
        data = q(READ, bytes((idx,)), READ_RESP)
        if len(data) != 256:
            raise RuntimeError(f"{channel}: READ {idx} length {len(data)} != 256")
        raw.extend(data)
    download_s = time.monotonic() - t_read

    if len(raw) != N_PIXELS * 2:
        raise RuntimeError(f"{channel}: readback length invalid")
    pixels = struct.unpack("<16384H", raw)
    mismatches = [(i, p, g) for i, (p, g) in enumerate(zip(pixels, golden)) if p != g]
    if mismatches:
        i, actual, expected = mismatches[0]
        raise RuntimeError(
            f"{channel}: bit-exact mismatch at pixel {i}: FPGA={actual}, "
            f"Stage7A={expected}; total mismatches={len(mismatches)}"
        )

    timings = {
        "upload_s": upload_s,
        "compute_wall_s": compute_wall_s,
        "download_s": download_s,
        "channel_wall_s": time.monotonic() - t0,
    }
    report = write_results(out_dir, channel, bytes(raw), state, timings)
    report.update({
        "channel": channel,
        "golden_source": "Stage-7A 128x128 fixed-point software reference",
        "golden_match_count": N_PIXELS,
        "golden_mismatch_count": 0,
        "same_uart_session": True,
        "core_reset_before_channel": True,
        "all_pass": True,
    })
    (out_dir / f"{channel}_board_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"[{channel}] ALL TESTS PASSED: {N_PIXELS}/{N_PIXELS} exact against Stage-7A")
    return report

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="offline vectors only; no FPGA contacted")
    parser.add_argument("--port", help="COM port, e.g. COM13")
    parser.add_argument("--baud", type=int, default=1_000_000)
    parser.add_argument("--timeout", type=float, default=90.0, help="compute timeout per channel")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0
    if not args.port:
        parser.error("real FPGA mode requires --port, e.g. --port COM13")
    if args.baud != 1_000_000:
        parser.error("Stage-7F UART is fixed at 1000000 baud")
    try:
        import serial
    except ImportError as exc:
        raise SystemExit("Missing pyserial; run python -m pip install -r requirements.txt") from exc

    digest = hashlib.sha256(MASK_FILE.read_bytes()).hexdigest()
    if digest != EXPECTED_MASK_SHA256:
        raise RuntimeError(f"Frozen mask mismatch: {digest}")

    out_root = args.out or (
        PROJECT / "results" / ("rgb128_golden_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    )
    out_root.mkdir(parents=True, exist_ok=True)
    seq_box = [0x7A00]
    reports = []
    started = time.monotonic()

    with serial.Serial(args.port, args.baud, bytesize=8, parity="N", stopbits=1,
                       timeout=0.05, write_timeout=5) as ser:
        time.sleep(0.2)
        ser.reset_input_buffer()
        caps = request(ser, CAPS, seq_box[0], b"", CAPS_RESP)
        seq_box[0] = (seq_box[0] + 1) & 0xFFFF
        if len(caps) != 12 or caps[:11] != CAPS_PREFIX or caps[11] != 40:
            raise RuntimeError(f"Wrong bitstream or invalid Stage-7F capability: {caps.hex()}")
        print("PASS: SP7F v1 128x128 / 4096 measurements / 16384 pixels / 40 outer")

        status = request(ser, STATUS, seq_box[0], b"", STATUS_RESP)
        seq_box[0] = (seq_box[0] + 1) & 0xFFFF
        if len(status) != 4 or struct.unpack("<I", status)[0] != args.baud:
            raise RuntimeError(f"UART status mismatch: {status.hex()}")
        print("PASS: UART 1 Mbps; one persistent serial session for R/G/B")

        for channel in CHANNELS:
            print(f"\n===== TRUE RGB GOLDEN RUN: {channel} =====")
            report = run_channel(ser, channel, seq_box, out_root / channel, args.timeout)
            reports.append(report)

        final_state = decode_state(request(ser, GET_STATE, seq_box[0], b"", STATE))
        seq_box[0] = (seq_box[0] + 1) & 0xFFFF
        if not final_state["done"] or final_state["loaded"] != N_MEAS:
            raise RuntimeError(f"Final UART/state check failed: {final_state}")
        print("PASS: UART remains responsive after R/G/B")

    # Merge the three bit-exact FPGA channels into a real RGB PNG.
    from PIL import Image
    channel_arrays = []
    for channel in CHANNELS:
        raw = (out_root / channel / f"{channel}_fpga_q11_le.bin").read_bytes()
        q11 = struct.unpack("<16384H", raw)
        u8 = bytes(
            max(0, min(255, (int(value) * 255 + 1024) // 2048))
            for value in q11
        )
        channel_arrays.append(Image.frombytes("L", (128, 128), u8))
    rgb = Image.merge("RGB", tuple(channel_arrays))
    rgb.save(out_root / "rgb128_fpga_reconstruction.png")

    source_path = DATA / "input_128_rgb.png"
    if source_path.is_file():
        source = Image.open(source_path).convert("RGB")
        source.save(out_root / "rgb128_reference_input.png")

    summary = {
        "stage": "Stage-7F RGB128 sequential single-core golden validation",
        "source_image": "Stage-7A synthetic_rgb128 common RGB source",
        "dimensions": [128, 128],
        "measurement_count_per_channel": N_MEAS,
        "total_measurements": 3 * N_MEAS,
        "pixels_per_channel": N_PIXELS,
        "outer_iterations": 40,
        "tv_inner_steps": 35,
        "mask_sha256": digest,
        "channels_order": list(CHANNELS),
        "one_persistent_uart_session": True,
        "single_compute_core_sequential_reuse": True,
        "all_channels_bit_exact": all(r["all_pass"] for r in reports),
        "rgb_image_reconstruction": True,
        "hardware_run": True,
        "physical_optical_measurements": False,
        "channel_reports": reports,
        "wall_total_s": time.monotonic() - started,
    }
    (out_root / "rgb128_board_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    manifest = []
    for path in sorted(out_root.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS.txt":
            manifest.append(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + str(path.relative_to(out_root)))
    (out_root / "SHA256SUMS.txt").write_text("\n".join(manifest) + "\n", encoding="ascii")

    print("\nALL TESTS PASSED: true 128x128 RGB R/G/B sequential reconstruction")
    print("RGB image:", out_root / "rgb128_fpga_reconstruction.png")
    print("Evidence:", out_root)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
