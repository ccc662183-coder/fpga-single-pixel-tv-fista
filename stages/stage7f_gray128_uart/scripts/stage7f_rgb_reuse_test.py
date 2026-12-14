#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-7F sequential-core reuse test over one persistent UART connection.

This is a hardware reuse test, not yet an RGB-image reconstruction: it runs
three independently validated vectors (cat, rocket, rgb_r) back-to-back through
the same 128x128 FPGA core, issuing core-only RESET between runs. The UART
serial handle remains open for the entire sequence.
"""
from __future__ import annotations

import argparse
import json
import struct
import time
from datetime import datetime
from pathlib import Path

from stage7f_board_run import (
    PROJECT, CAPS, CAPS_RESP, CAPS_PREFIX, STATUS, STATUS_RESP,
    RESET, RESET_ACK, LOAD, LOAD_ACK, START, START_ACK,
    GET_STATE, STATE, READ, READ_RESP,
    N_MEAS, N_PIXELS, READ_CHUNKS, chunks, decode_state,
    load_vectors, request, software_self_test, write_results,
)

DEFAULT_DATASETS = ("cat", "rocket", "rgb_r")


def run_one_channel(ser, dataset: str, out_dir: Path, seq_box: list[int], timeout: float) -> dict:
    """Reset, load, compute, read back and compare one known-good vector."""
    def q(typ: int, payload: bytes, reply_type: int, reply_timeout: float = 5.0) -> bytes:
        seq = seq_box[0]
        reply = request(ser, typ, seq, payload, reply_type, timeout=reply_timeout)
        seq_box[0] = (seq + 1) & 0xFFFF
        return reply

    words, golden = load_vectors(dataset)
    if len(words) != N_MEAS or len(golden) != N_PIXELS:
        raise AssertionError(f"{dataset}: unexpected vector dimensions")

    t0 = time.monotonic()
    reset_ack = q(RESET, b"", RESET_ACK)
    if reset_ack != b"\x00":
        raise RuntimeError(f"{dataset}: compute-core RESET ACK invalid: {reset_ack.hex()}")

    reset_state = decode_state(q(GET_STATE, b"", STATE))
    if reset_state["loaded"] != 0 or reset_state["done"] or reset_state["busy"]:
        raise RuntimeError(f"{dataset}: core did not return to clean state after RESET: {reset_state}")

    t_load = time.monotonic()
    for idx, payload, _sl in chunks(words):
        ack = q(LOAD, payload, LOAD_ACK)
        if len(ack) != 4:
            raise RuntimeError(f"{dataset}: LOAD {idx} ACK length {len(ack)} != 4")
        ack_idx, loaded, err = struct.unpack("<BHB", ack)
        expected = min((idx + 1) * 63, N_MEAS)
        if (ack_idx, loaded, err) != (idx, expected, 0):
            raise RuntimeError(
                f"{dataset}: LOAD ACK mismatch got={(ack_idx, loaded, err)} "
                f"expected={(idx, expected, 0)}"
            )
        if idx in (0, 16, 32, 48, 64, 65):
            print(f"[{dataset}] LOAD: {loaded}/{N_MEAS} words acknowledged")
    upload_s = time.monotonic() - t_load

    state = decode_state(q(GET_STATE, b"", STATE))
    if not state["ready"] or state["loaded"] != N_MEAS or state["range_error"] or state["protocol_error"]:
        raise RuntimeError(f"{dataset}: core not ready after LOAD: {state}")

    if q(START, b"", START_ACK) != b"\x00":
        raise RuntimeError(f"{dataset}: START ACK invalid")

    t_compute = time.monotonic()
    last_print = -1
    while True:
        state = decode_state(q(GET_STATE, b"", STATE))
        if state["range_error"] or state["protocol_error"]:
            raise RuntimeError(f"{dataset}: FPGA numerical/protocol error: {state}")
        if state["done"]:
            break
        if time.monotonic() - t_compute > timeout:
            raise TimeoutError(f"{dataset}: compute timeout; last state={state}")
        it = state["outer_index"]
        if it != last_print and it % 5 == 0:
            print(f"[{dataset}] FPGA computing outer index {it}, cycles={state['compute_cycles']:,}")
            last_print = it
        time.sleep(0.2)
    compute_wall_s = time.monotonic() - t_compute

    if state["completed_outer_iterations"] != 40:
        raise RuntimeError(f"{dataset}: expected 40 completed outer iterations, got {state}")
    print(f"[{dataset}] PASS: 40 rounds done, {state['compute_cycles']:,} core cycles")

    t_read = time.monotonic()
    raw = bytearray()
    for idx in range(READ_CHUNKS):
        payload = q(READ, bytes((idx,)), READ_RESP)
        if len(payload) != 256:
            raise RuntimeError(f"{dataset}: READ {idx} length {len(payload)} != 256")
        raw.extend(payload)
    download_s = time.monotonic() - t_read

    if len(raw) != N_PIXELS * 2:
        raise RuntimeError(f"{dataset}: readback size {len(raw)} != {N_PIXELS * 2}")
    pixels = struct.unpack("<16384H", raw)
    mismatch = [(i, p, g) for i, (p, g) in enumerate(zip(pixels, golden)) if p != g]
    if mismatch:
        i, p, g = mismatch[0]
        raise RuntimeError(
            f"{dataset}: bit-exact compare failed; first index={i}, FPGA={p}, golden={g}, "
            f"total mismatches={len(mismatch)}"
        )

    timings = {
        "upload_s": upload_s,
        "compute_wall_s": compute_wall_s,
        "download_s": download_s,
        "channel_wall_s": time.monotonic() - t0,
    }
    report = write_results(out_dir, dataset, bytes(raw), state, timings)
    report.update({"match_count": N_PIXELS, "mismatch_count": 0, "all_pass": True,
                   "same_uart_session": True, "reset_before_channel": True})
    (out_dir / "board_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"[{dataset}] ALL TESTS PASSED: {N_PIXELS}/{N_PIXELS} exact")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true", help="offline checks only; does not contact FPGA")
    ap.add_argument("--port", help="COM10, COM13, etc.; required for real-board mode")
    ap.add_argument("--baud", type=int, default=1_000_000)
    ap.add_argument("--timeout", type=float, default=90.0, help="compute timeout per channel, seconds")
    ap.add_argument("--datasets", nargs="+", choices=DEFAULT_DATASETS, default=list(DEFAULT_DATASETS),
                    help="known-good independent vectors used to verify sequential core reuse")
    ap.add_argument("--out", type=Path, default=None, help="output root directory")
    args = ap.parse_args()

    if args.self_test:
        software_self_test()
        for name in args.datasets:
            words, golden = load_vectors(name)
            assert len(words) == N_MEAS and len(golden) == N_PIXELS
            assert len(list(chunks(words))) == 66
        print("ALL TESTS PASSED: sequential reuse host-side vectors and framing (NO FPGA contacted)")
        return 0

    if not args.port:
        ap.error("real FPGA mode requires --port, e.g. --port COM10")
    if args.baud != 1_000_000:
        ap.error("Stage-7F firmware is fixed at 1000000 baud")

    try:
        import serial
    except ImportError as exc:
        raise SystemExit("Missing pyserial: python -m pip install pyserial") from exc

    started = time.monotonic()
    seq_box = [0x7800]
    out_root = args.out or (PROJECT / "results" / ("sequential_reuse_" + datetime.now().strftime("%Y%m%d_%H%M%S")))
    out_root.mkdir(parents=True, exist_ok=True)
    reports = []

    # One serial.Serial context for the complete R/G/B-style sequence.
    with serial.Serial(args.port, args.baud, bytesize=8, parity="N", stopbits=1,
                       timeout=0.05, write_timeout=5) as ser:
        time.sleep(0.2)
        ser.reset_input_buffer()
        caps = request(ser, CAPS, seq_box[0], b"", CAPS_RESP)
        seq_box[0] = (seq_box[0] + 1) & 0xFFFF
        if len(caps) != 12 or caps[:11] != CAPS_PREFIX or caps[11] != 40:
            raise RuntimeError(f"Wrong bitstream or invalid SP7F capability: {caps.hex()}")
        print("PASS: SP7F 128x128, 4096 measurements, 16384 pixels, 40 outer iterations")

        baud_reply = request(ser, STATUS, seq_box[0], b"", STATUS_RESP)
        seq_box[0] = (seq_box[0] + 1) & 0xFFFF
        if len(baud_reply) != 4 or struct.unpack("<I", baud_reply)[0] != args.baud:
            raise RuntimeError(f"UART baud capability mismatch: {baud_reply.hex()}")
        print(f"PASS: UART {args.baud} bps; keeping this one serial session open for all channels")

        for index, dataset in enumerate(args.datasets, 1):
            print(f"\n===== SEQUENTIAL RUN {index}/{len(args.datasets)}: {dataset} =====")
            channel_dir = out_root / f"{index:02d}_{dataset}"
            report = run_one_channel(ser, dataset, channel_dir, seq_box, args.timeout)
            reports.append(report)

        # A final request proves the UART packet path is still responsive after all runs.
        final_state = request(ser, GET_STATE, seq_box[0], b"", STATE)
        seq_box[0] = (seq_box[0] + 1) & 0xFFFF
        final_decoded = decode_state(final_state)
        if not final_decoded["done"] or final_decoded["loaded"] != N_MEAS:
            raise RuntimeError(f"UART final status check failed after sequential runs: {final_decoded}")
        print("PASS: UART remains responsive after all sequential core runs")

    summary = {
        "stage": "7F-sequential-core-reuse-test",
        "purpose": "Verify repeated independent 128x128 reconstructions through one compute core and one persistent UART session",
        "datasets": list(args.datasets),
        "all_pass": all(r.get("all_pass") for r in reports),
        "channel_reports": reports,
        "wall_total_s": time.monotonic() - started,
        "rgb_image_reconstruction": False,
        "note": "cat/rocket/rgb_r are three independent known-good regression vectors, not the R/G/B channels of one common RGB source image.",
    }
    (out_root / "sequential_reuse_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("\nALL TESTS PASSED: sequential core reuse across " + str(len(reports)) + " runs")
    print("Evidence:", out_root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
