#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-6B RGB extension: exact frozen Stage-0.2 algorithm, PC-side only.

No hardware or optical acquisition is performed in this module.
Each R/G/B plane is treated as an independent 64x64 grayscale image.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw, ImageOps
from skimage.metrics import structural_similarity

ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / "reference"
if str(REFERENCE) not in sys.path:
    sys.path.insert(0, str(REFERENCE))

import stage0_2_fixedpoint as golden_ref

SIDE = 64
CHANNELS = ("R", "G", "B")
MEASUREMENTS = 1024
ONE = 2048
FROZEN_SETTINGS = {
    "side": SIDE,
    "measures_per_channel": MEASUREMENTS,
    "operator": "W = H_4096 / 64, 2-D sequency-ranked low-order mask",
    "measurement_order": "ascending row-major indices of Sylvester-order FWHT mask",
    "measurement_format": "signed int32 S32.F11, two's-complement ASCII hex",
    "output_format": "signed int16 Q5.11, two's-complement ASCII hex",
    "tv_lambda_q11": 20,
    "outer_iters": 40,
    "tv_inner_iters": 35,
    "core_clock_hz": 50_000_000,
    "execution": "PC fixed-point reference ONLY; separate board test required",
}


class RGBRangeError(RuntimeError):
    """Raises on fixed-point overflow; no silent saturation or wraparound."""


@dataclass
class ChannelOutput:
    name: str
    original: np.ndarray
    measurements: np.ndarray
    reconstruction: np.ndarray
    direct: np.ndarray
    image_q11: np.ndarray
    psnr_db: float
    ssim: float
    direct_psnr_db: float
    seconds_pc: float


def read_rgb_image(path: str | Path) -> np.ndarray:
    """Read user RGB input; resize ONCE to 64x64 before splitting channels.

    EXIF orientation is applied. Alpha is composited over WHITE, not dropped.
    """
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened)
        if image.mode in ("RGBA", "LA") or "transparency" in image.info:
            alpha = image.convert("RGBA")
            white = Image.new("RGBA", image.size, (255, 255, 255, 255))
            image = Image.alpha_composite(white, alpha).convert("RGB")
        else:
            image = image.convert("RGB")
        image = image.resize((SIDE, SIDE), Image.Resampling.LANCZOS)
        out = np.asarray(image, dtype=np.uint8).copy()
    return out


def validate_reference() -> tuple[np.ndarray, np.ndarray]:
    # Independently copied frozen ROM prevents accidental mask drift.
    mask = golden_ref.mask_low_sequency()
    assert mask.shape == (SIDE, SIDE)
    assert int(mask.sum()) == MEASUREMENTS
    mask_file = REFERENCE / "stage0_2_fixedpoint/data/mask_4096_rowmajor.mem"
    mask_bytes = mask_file.read_text(encoding="ascii").split()
    assert len(mask_bytes) == SIDE * SIDE
    saved = np.asarray([int(x) for x in mask_bytes], dtype=np.uint8).reshape((SIDE, SIDE))
    if not np.array_equal(mask.astype(np.uint8), saved):
        raise RuntimeError("Frozen measurement mask and model mask disagree")
    return mask, np.flatnonzero(mask.reshape(-1))


def q11_to_rgb(channels: np.ndarray) -> np.ndarray:
    """Convert 64x64x3 Q11 values to 8-bit RGB, without fake color correction."""
    a = np.asarray(channels, dtype=np.int64)
    if a.shape != (SIDE, SIDE, 3):
        raise ValueError(f"Expected 64x64x3; received {a.shape}")
    return np.uint8(np.clip((a * 255 + (ONE // 2)) // ONE, 0, 255))


def psnr_rgb(source_u8: np.ndarray, reconstruction_q11: np.ndarray) -> float:
    """One RGB PSNR from the JOINT R/G/B MSE, not mean of channel PSNR."""
    a = source_u8.astype(np.float64) / 255.0
    b = reconstruction_q11.astype(np.float64) / ONE
    mse = float(np.mean((a - b) ** 2))
    return float("inf") if mse == 0 else 10.0 * math.log10(1.0 / mse)


def color_ssim(source_u8: np.ndarray, reconstruction_q11: np.ndarray) -> float:
    return float(structural_similarity(
        source_u8.astype(np.float64) / 255.0,
        reconstruction_q11.astype(np.float64) / ONE,
        data_range=1.0,
        channel_axis=-1,
    ))


def process_channel(rgb64_u8: np.ndarray, channel: int, mask: np.ndarray,
                    indices: np.ndarray) -> ChannelOutput:
    src = rgb64_u8[:, :, channel].copy()
    t0 = perf_counter()
    try:
        res = golden_ref.fista_q11(src, mask)
    except (ValueError, OverflowError, FloatingPointError) as exc:
        raise RGBRangeError(f"{CHANNELS[channel]} 通道定点检查失败：{exc}") from exc

    # These are EXACT values from the frozen Q11 model; never re-quantize them.
    measurements = res["measurements_q11_full"].reshape(-1)[indices].astype(np.int64)
    expected = res["reconstruction_q11"].astype(np.int64)
    direct = res["direct_q11"].astype(np.int64)
    input_q11 = res["image_q11"].astype(np.int64)
    if measurements.shape != (MEASUREMENTS,) or expected.shape != (SIDE, SIDE):
        raise RuntimeError("Unexpected algorithm output shape")
    if np.any((measurements < -(1 << 31)) | (measurements >= (1 << 31))):
        raise RGBRangeError(f"{CHANNELS[channel]} 测量值超过 int32")
    if np.any((expected < -32768) | (expected > 32767)):
        raise RGBRangeError(f"{CHANNELS[channel]} 黄金像素超过 int16")
    ref_arr = src.astype(np.float64) / 255
    recon_arr = expected.astype(np.float64) / ONE
    direct_arr = direct.astype(np.float64) / ONE
    return ChannelOutput(
        name=CHANNELS[channel], original=src, measurements=measurements,
        reconstruction=expected, direct=direct, image_q11=input_q11,
        psnr_db=golden_ref.psnr(ref_arr, recon_arr),
        direct_psnr_db=golden_ref.psnr(ref_arr, direct_arr),
        ssim=float(structural_similarity(ref_arr, recon_arr, data_range=1.0)),
        seconds_pc=perf_counter() - t0,
    )


def write_twos_complement(path: Path, data: np.ndarray, bits: int) -> None:
    a = np.asarray(data, dtype=np.int64).reshape(-1)
    lower, upper = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    if np.any((a < lower) | (a > upper)):
        raise OverflowError(f"Output file {path.name} exceeds int{bits}")
    path.parent.mkdir(parents=True, exist_ok=True)
    mask = (1 << bits) - 1
    with path.open("w", encoding="ascii", newline="\n") as f:
        for value in a:
            f.write(f"{int(value) & mask:0{bits // 4}x}\n")


def read_signed_hex(path: str | Path, bits: int) -> np.ndarray:
    values = [int(x, 16) for x in Path(path).read_text(encoding="ascii").split()]
    if any(v < 0 or v >= (1 << bits) for v in values):
        raise ValueError(f"Hex values in {path} are outside unsigned {bits}-bit encoding")
    return np.asarray([v - (1 << bits) if v & (1 << (bits - 1)) else v for v in values],
                      dtype=np.int64)


def make_comparison(image_u8: np.ndarray, direct_q11: np.ndarray,
                    reconstruction_q11: np.ndarray, labels=("Original RGB", "Backprojection", "PC Golden RGB")) -> Image.Image:
    src = [image_u8, q11_to_rgb(direct_q11), q11_to_rgb(reconstruction_q11)]
    side = 256
    band = 28
    gap = 12
    panel = Image.new("RGB", (3 * side + 4 * gap, side + band + 2 * gap), "white")
    draw = ImageDraw.Draw(panel)
    for i, (label, a) in enumerate(zip(labels, src)):
        x = gap + i * (side + gap)
        draw.text((x, gap + 4), label, fill="black")
        panel.paste(Image.fromarray(a, "RGB").resize((side, side), Image.Resampling.NEAREST),
                    (x, gap + band))
    return panel


def _manifest(path: Path) -> None:
    # Only list already-existing files, and never include the manifest itself.
    lines = []
    for p in sorted(path.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            lines.append(f"{digest}  {p.relative_to(path).as_posix()}")
    (path / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_rgb(input_path: str | Path, output_path: str | Path) -> dict:
    """Create all three golden channels and board-ready vector files atomically.

    A failed channel does NOT leave a misleading, complete-looking RGB result.
    """
    source = Path(input_path).resolve()
    output = Path(output_path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if output == source.parent:
        raise ValueError("Output directory must not equal input image directory")
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Output folder must be empty/new: {output}")
    mask, indices = validate_reference()
    rgb = read_rgb_image(source)

    processed: list[ChannelOutput] = []
    try:
        for ch in range(3):
            processed.append(process_channel(rgb, ch, mask, indices))
    except RGBRangeError as exc:
        raise RGBRangeError(f"整张 RGB 图像未通过黄金验证：{exc}。未生成伪造的完整结果。") from exc

    recon = np.stack([d.reconstruction for d in processed], axis=-1)
    direct = np.stack([d.direct for d in processed], axis=-1)
    output.mkdir(parents=True, exist_ok=True)
    data_dir = output / "data"
    data_dir.mkdir(exist_ok=True)

    for item in processed:
        prefix = item.name.lower()
        write_twos_complement(data_dir / f"{prefix}_measurements_q11_s32.mem",item.measurements,32)
        write_twos_complement(data_dir / f"{prefix}_expected_final_q11_s16.mem",item.reconstruction,16)
        write_twos_complement(data_dir / f"{prefix}_direct_q11_s16.mem",item.direct,16)
        write_twos_complement(data_dir / f"{prefix}_input_q11_s16.mem",item.image_q11,16)
    # Extra human-readable decimal list; .mem is two's-complement HEX, not decimal.
    (data_dir / "measurement_indices_decimal.txt").write_text(
        "\n".join(map(str, indices.tolist())) + "\n", encoding="ascii")
    (data_dir / "mask_4096_rowmajor.mem").write_text(
        "\n".join("1" if bit else "0" for bit in mask.ravel()) + "\n", encoding="ascii")
    Image.fromarray(rgb, "RGB").save(output / "original_rgb.png")
    Image.fromarray(q11_to_rgb(direct), "RGB").save(output / "direct_rgb.png")
    Image.fromarray(q11_to_rgb(recon), "RGB").save(output / "golden_rgb.png")
    make_comparison(rgb, direct, recon).save(output / "comparison.png")

    summary = {
        "stage": "Stage-6B2",
        "status": "PC_GOLDEN_VERIFIED_NO_BOARD_EXECUTION",
        "source_file_name": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "pipeline": "RGB split -> three independent low-sequency Hadamard measurements -> exact fixed-point TV-FISTA -> RGB merge",
        "settings": FROZEN_SETTINGS,
        "rgb_psnr_db": psnr_rgb(rgb, recon),
        "rgb_direct_psnr_db": psnr_rgb(rgb, direct),
        "rgb_ssim": color_ssim(rgb, recon),
        "per_channel": {
            item.name: {
                "psnr_db": item.psnr_db,
                "direct_psnr_db": item.direct_psnr_db,
                "ssim": item.ssim,
                "measurement_count": int(item.measurements.size),
                "output_count": int(item.reconstruction.size),
                "final_min_q11": int(item.reconstruction.min()),
                "final_max_q11": int(item.reconstruction.max()),
                "final_sum_q11": int(item.reconstruction.sum()),
                "pc_reference_time_seconds": item.seconds_pc,
                "hardware_match": None,
            } for item in processed
        },
        "pc_reference_runtime_seconds": float(sum(item.seconds_pc for item in processed)),
        "board_validation": "NOT RUN - requires Stage-5D UART/board connection and three readbacks",
        "input_note": "Simulated measurements computed from one RGB file, not physical optical measurements",
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    _manifest(output)
    return summary
