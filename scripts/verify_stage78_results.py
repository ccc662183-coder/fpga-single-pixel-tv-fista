"""Offline checks of archived AX7020 output. No serial port or Vivado needed."""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGES = ROOT / "stages"
GRAY = STAGES / "stage7f_gray128_uart/data"
RGB = STAGES / "stage8_rgb128_autonomous_v1_2_bram/data"
REF = RGB / "rgb128_reference"
BOARD = ROOT / "results/stage7/board"
RUN = ROOT / "results/stage8/rgb8_20261210_170343"


def check(condition, label):
    if not condition:
        raise ValueError(label)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def words(path, count=16384):
    values = [int(x, 16) for x in path.read_text(encoding="ascii").split()]
    check(len(values) == count, f"{path.name}: expected {count} words")
    return values


def compare(raw, reference, digest):
    binary = raw.read_bytes()
    check(hashlib.sha256(binary).hexdigest() == digest, f"Bad hash: {raw.name}")
    check(binary == struct.pack("<16384H", *reference), f"Mismatch: {raw.name}")


def gray():
    repeated = read_json(BOARD / "sequential_reuse_20261203_161804/sequential_reuse_summary.json")
    names = ["cat", "rocket", "rgb_r"]
    check(repeated["datasets"] == names and repeated["all_pass"]
          and not repeated["rgb_image_reconstruction"], "Stage-7F reuse report")
    for name, second in zip(names, repeated["channel_reports"], strict=True):
        directory, = BOARD.glob(name + "_20261202_*")
        report = read_json(directory / "board_report.json")
        digest = report["output_sha256"]
        compare(directory / f"{name}_fpga_q11_le.bin", words(GRAY / f"{name}_expected_final.mem"), digest)
        cycles = report["final_state"]["compute_cycles"]
        for r in (report, second):
            state = r["final_state"]
            check(r["dataset"] == name and r["output_sha256"] == digest
                  and r["match_count"] == 16384 and r["mismatch_count"] == 0
                  and r["all_pass"] and r["tv_inner_steps"] == 35
                  and r["outer_iterations"] == state["completed_outer_iterations"] == 40
                  and state["loaded"] == 4096 and state["done"] and not state["busy"]
                  and not (state["range_error"] or state["protocol_error"] or state["uart_crc_errors"])
                  and cycles == state["compute_cycles"] and r["FPGA_clock_hz"] == 50_000_000
                  and cycles / 50_000_000 == r["compute_time_50mhz_s"], name)
        print(f"PASS SP7F {name}: 16384/16384 exact, {cycles} cycles, repeat hash agrees")


def rgb():
    report = read_json(RUN / "board_report.json")
    state = report["fpga_final_status"]
    cycles = report["core_cycles_total"]
    check(report["firmware"] == "RGB8 v1" and report["source"] == "REAL UART"
          and report["one_rgb_start"] and report["load_packets"] == 198
          and report["read_packets"] == 384 and report["fpga_internal_channel_sequence"] == list("RGB")
          and report["outer_each"] == 40 and report["tv_inner_each"] == 35
          and report["all_golden_exact"] and report["matched_components"] == 49152
          and state["done"] and not state["failed"] and not state["busy"]
          and state["completed_mask"] == 7 and state["outer_index"] == 39
          and state["loaded"] == report["measurement_words"] == 12288
          and cycles == state["core_cycles_total"] == sum(state["channel_cycles"].values())
          and report["clock_hz"] == 50_000_000 and cycles / 50_000_000 == report["core_s_total"],
          "Stage-8 status, packet count or cycle mismatch")
    for line in (RUN / "SHA256SUMS.txt").read_text().splitlines():
        digest, name = line.split()
        check(hashlib.sha256((RUN / name).read_bytes()).hexdigest() == digest, name)
    values, first = [], []
    for c in "RGB":
        final = words(REF / f"{c}_expected_final_s16_q11.mem")
        compare(RUN / f"{c}_fpga_q11_le.bin", final, report["sha256_output"][c])
        check(words(RUN / f"{c}_fpga_q11.mem") == final, c)
        values.extend(words(REF / f"{c}_measurements_s32_q11.mem", 4096))
        first.extend(words(REF / f"{c}_expected_iter1_s16_q11.mem"))
    check(values == words(RGB / "packed_rgb128_meas_12288.mem", 12288), "RGB inputs")
    check(first == words(RGB / "packed_rgb128_expected_oneiter_49152.mem", 49152), "RGB one-iteration vectors")
    print(f"PASS RGB8: 49152/49152 exact, {cycles} cycles, {cycles / 50_000_000:.8f} s")


def regenerate():
    sys.path.insert(0, str(STAGES / "stage7a_128_reference"))
    import stage7a_fixedpoint as model

    inputs = STAGES / "stage7a_128_reference/data/input"
    color = model.image_u8(inputs / "synthetic_rgb64.png", 128, rgb=True)
    cfg = model.Config(128)
    mask = model.low_mask(cfg).astype(int).ravel().tolist()
    for folder in (GRAY, RGB, REF):
        check(words(folder / "mask_16384_rowmajor.mem") == mask, "mask")
    for name in ("cat", "rocket", "R", "G", "B"):
        if name in ("R", "G", "B"):
            plane = color[:, :, "RGB".index(name)]
            files = [REF / f"{name}_{suffix}.mem" for suffix in
                     ("measurements_s32_q11", "expected_iter1_s16_q11", "expected_final_s16_q11")]
        else:
            plane = model.image_u8(inputs / ("cat64.png" if name == "cat" else "rocket.png"), 128)
            files = [GRAY / f"{name}_{suffix}.mem" for suffix in ("meas", "expected_iter1", "expected_final")]
        full = model.int_reference(plane, cfg, False)
        one = model.int_reference(plane, model.Config(128, outer=1), False)
        check(words(files[0], 4096) == [int(x) & 0xffffffff for x in full["measurements"]], name)
        for f, result in zip(files[1:], (one, full), strict=True):
            check(words(f) == result["reconstruction"].ravel().tolist(), f.name)
        for folder in (GRAY, RGB):
            check(words(folder / "fista_beta_q15.hex", 40) == list(full["beta_q15"]), "beta ROM")
        if name == "R":
            for f, suffix in zip(files, ("meas", "expected_iter1", "expected_final"), strict=True):
                check(f.read_bytes() == (GRAY / f"rgb_r_{suffix}.mem").read_bytes(), suffix)
        print(f"PASS Stage-7A {name}: measurements, 1x35 and 40x35")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recompute", action="store_true", help="Run Stage-7A after prepare_test_images.py")
    if parser.parse_args().recompute:
        regenerate()
    gray()
    rgb()
