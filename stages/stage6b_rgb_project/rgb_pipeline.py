#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Command-line entrypoint for reproducible Stage-6B1/6B2 RGB experiment."""
import argparse
import sys
from datetime import datetime
from pathlib import Path
from rgb_core import ROOT, run_rgb, RGBRangeError


def main():
    parser = argparse.ArgumentParser(description="Stage-6B RGB measurement + frozen fixed-point golden, PC ONLY")
    parser.add_argument("--image", type=Path, default=ROOT / "examples" / "synthetic_rgb64.png", help="Original RGB image")
    parser.add_argument("--out", type=Path, default=None, help="New or empty output directory; omitted => timestamped results folder")
    args = parser.parse_args()
    try:
        output = args.out or (ROOT / "results" / ("rgb_gold_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f")))
        summary = run_rgb(args.image, output)
    except (OSError, ValueError, RGBRangeError, AssertionError) as exc:
        print(f"FAILED, no accepted RGB result: {exc}", file=sys.stderr)
        return 1
    print("PASS: Stage-6B RGB three-channel PC fixed-point reference")
    for name, data in summary["per_channel"].items():
        print(f"PASS: {name} 1024 measurements -> 4096 Q11 pixels; PSNR={data['psnr_db']:.3f} dB; sum={data['final_sum_q11']}")
    print(f"PASS: joint RGB PSNR={summary['rgb_psnr_db']:.3f} dB; SSIM={summary['rgb_ssim']:.5f}")
    print(f"PASS: output={output.resolve()}")
    print("NOTICE: This is SOFTWARE golden; no AX7020 UART transfer or physical board execution was performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
