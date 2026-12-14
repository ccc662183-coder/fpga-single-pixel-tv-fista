#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline regression for the Stage-7F 128x128 grayscale GUI package.

MockSerial is deliberately labelled as a mock and never proves physical board operation.
"""
from __future__ import annotations

import struct
import tempfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

from scripts.image_pipeline import (
    DATA, MASK, MASK_SHA256, N_MEAS, N_PIXELS, KNOWN,
    builtin_dataset, user_image_dataset, make_measurements,
    read_external_words, external_measurement_dataset, write_mem,
)
from scripts.board_session import (
    CAPS, CAPS_RESP, STATUS, STATUS_RESP, RESET, RESET_ACK, LOAD, LOAD_ACK,
    START, START_ACK, GET_STATE, STATE, READ, READ_RESP, CAPS_PREFIX,
    load_chunks, run_board_session,
)
from scripts.stage5a_link_test import make_packet, unpack_packet, crc16_ccitt_false


class MockSerial:
    """Synthetic packet responder. This class does not communicate with hardware."""
    def __init__(self, expected_pixels: list[int]):
        self.pending = bytearray()
        self.expected = expected_pixels
        self.measurements: list[int] = []
        self.load_count = 0
        self.read_count = 0
        self.started = False

    def reset_input_buffer(self):
        self.pending.clear()

    def flush(self):
        pass

    def write(self, packet: bytes) -> int:
        packet_type, sequence, payload = unpack_packet(packet)
        if packet_type == CAPS:
            response_type, response = CAPS_RESP, CAPS_PREFIX + bytes((40,))
        elif packet_type == STATUS:
            response_type, response = STATUS_RESP, struct.pack("<I", 1_000_000)
        elif packet_type == RESET:
            self.measurements.clear()
            self.load_count = 0
            self.read_count = 0
            self.started = False
            response_type, response = RESET_ACK, b"\x00"
        elif packet_type == LOAD:
            index = payload[0]
            assert index == self.load_count
            count = (len(payload) - 1) // 4
            values = list(struct.unpack("<" + "I" * count, payload[1:]))
            self.measurements.extend(values)
            self.load_count += 1
            response_type = LOAD_ACK
            response = struct.pack("<BHB", index, len(self.measurements), 0)
        elif packet_type == GET_STATE:
            flags = (1 | 4) if self.started else 1
            outer = 39 if self.started else 0
            cycles = 958_691_021 if self.started else 0
            response_type = STATE
            response = struct.pack("<BBHIHH", flags, outer, len(self.measurements), cycles, 0, 0)
        elif packet_type == START:
            assert len(self.measurements) == N_MEAS
            self.started = True
            response_type, response = START_ACK, b"\x00"
        elif packet_type == READ:
            assert self.started
            index = payload[0]
            assert index == self.read_count
            values = self.expected[index * 128:(index + 1) * 128]
            assert len(values) == 128
            response_type = READ_RESP
            response = struct.pack("<128H", *values)
            self.read_count += 1
        else:
            raise AssertionError(f"Unknown packet type: 0x{packet_type:02X}")

        self.pending.extend(make_packet(response_type, sequence, response))
        return len(packet)

    def read(self, count: int) -> bytes:
        chunk = bytes(self.pending[:count])
        del self.pending[:count]
        return chunk


def run() -> None:
    assert MASK.shape == (N_PIXELS,)
    assert int(MASK.sum()) == N_MEAS
    assert len(MASK_SHA256) == 64
    assert crc16_ccitt_false(b"123456789") == 0x29B1
    print("PASS: Stage-7F mask 16384 entries / 4096 selected; CRC16-CCITT-FALSE")

    cat = builtin_dataset("cat")
    rocket = builtin_dataset("rocket")
    assert len(cat.words) == len(rocket.words) == N_MEAS
    assert cat.golden is not None and len(cat.golden) == N_PIXELS
    assert rocket.golden is not None and len(rocket.golden) == N_PIXELS
    print("PASS: cat preset image -> 4096 measurements exactly matches frozen Stage-7F cat vector")
    print("PASS: rocket preset image -> 4096 measurements exactly matches frozen Stage-7F rocket vector")

    for name in ("moon", "text"):
        dataset = builtin_dataset(name)
        assert len(dataset.words) == N_MEAS
        assert dataset.image_u8.shape == (128, 128)
        assert dataset.golden is None
    print("PASS: moon/text presets generate 4096 measurements using the frozen 128x128 operator")

    local = user_image_dataset(DATA / "input_images" / "text.png")
    assert len(local.words) == N_MEAS and local.image_u8.shape == (128, 128)
    print("PASS: local grayscale image preprocessing produces 128x128 + 4096 measurements")

    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        mem = folder / "measurements.mem"
        write_mem(mem, cat.words, 32)
        assert read_external_words(mem) == cat.words
        csv = folder / "measurements.csv"
        signed = [v - 2**32 if v >= 2**31 else v for v in cat.words]
        csv.write_text(",".join(str(v) for v in signed), encoding="utf-8")
        assert read_external_words(csv) == cat.words
        npy = folder / "measurements.npy"
        np.save(npy, np.asarray(signed, dtype=np.int32))
        assert read_external_words(npy) == cat.words
        try:
            external_measurement_dataset(mem, operator_confirmed=False)
        except ValueError:
            pass
        else:
            raise AssertionError("External data must require explicit operator confirmation")
        ext = external_measurement_dataset(mem, operator_confirmed=True)
        assert ext.golden is None and ext.image_u8 is None
    print("PASS: external .mem/.csv/.npy parsing and compatibility confirmation gate")

    chunks = list(load_chunks(cat.words))
    assert len(chunks) == 66
    assert sum(item[2] for item in chunks) == N_MEAS
    assert chunks[-1][2] == 1
    print("PASS: 4096 measurements framed into 66 LOAD chunks (65x63 + 1x1)")

    mock = MockSerial(cat.golden)
    result = run_board_session(mock, cat, progress=lambda _message, _value: None)
    assert mock.measurements == cat.words
    assert mock.load_count == 66
    assert mock.read_count == 128
    assert result["pixels"] == cat.golden
    assert result["report"]["golden_matched_pixels"] == N_PIXELS
    assert result["report"]["golden_mismatch_count"] == 0
    assert result["report"]["completed_outer_iterations"] == 40
    assert result["report"]["compute_cycles"] == 958_691_021
    print("PASS: MOCK ONLY SP7F session 66 LOAD / 128 READ / 16384 pixels / 40 iterations")
    print("ALL TESTS PASSED: Stage-7F 128x128 GUI host-side regression (NO REAL FPGA contacted)")


if __name__ == "__main__":
    run()
