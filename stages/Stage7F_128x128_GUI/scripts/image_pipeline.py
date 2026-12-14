#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-7F 128x128 grayscale image and measurement preparation.

The measurement convention is frozen to the Stage-7F hardware project:
- grayscale uint8 image resized to 128x128 with Pillow LANCZOS
- Q5.11 conversion: (u8 * 2048 + 127) // 255
- 16384-point natural Sylvester Hadamard FWHT
- normalized coefficients: arithmetic right shift by 7
- select the 4096 entries indicated by mask_16384_rowmajor.mem
- transmit signed S32.F11 bit patterns as uint32 little-endian words
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import hashlib
import re

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
IMAGE_DIR = DATA / "input_images"

SIDE = 128
N_PIXELS = SIDE * SIDE
N_MEAS = 4096
Q11_ONE = 2048
FRAC_BITS = 11
KNOWN = ("cat", "moon", "rocket", "text")
PRESET_LABELS = {
    "cat": "小猫（Stage-7F 冻结向量）",
    "moon": "月球",
    "rocket": "火箭（Stage-7F 冻结向量）",
    "text": "文字",
}


def read_mask() -> np.ndarray:
    values = np.asarray(
        [int(token, 10) for token in (DATA / "mask_16384_rowmajor.mem").read_text(encoding="ascii").split()],
        dtype=np.uint8,
    )
    if values.shape != (N_PIXELS,) or int(values.sum()) != N_MEAS:
        raise ValueError("Stage-7F mask must contain exactly 16384 bits and 4096 selected entries")
    if np.any((values != 0) & (values != 1)):
        raise ValueError("Stage-7F mask contains values other than 0 or 1")
    return values.astype(bool)


MASK = read_mask()
MASK_SHA256 = hashlib.sha256((DATA / "mask_16384_rowmajor.mem").read_bytes()).hexdigest()


def fwht_16384_int(values: np.ndarray) -> np.ndarray:
    """In-place-style integer FWHT over exactly 16384 natural-order samples."""
    a = np.asarray(values, dtype=np.int64).reshape(-1).copy()
    if a.size != N_PIXELS:
        raise ValueError(f"FWHT input must contain exactly {N_PIXELS} values")
    stride = 1
    while stride < N_PIXELS:
        blocks = a.reshape(-1, 2, stride)
        lo = blocks[:, 0, :].copy()
        hi = blocks[:, 1, :].copy()
        blocks[:, 0, :] = lo + hi
        blocks[:, 1, :] = lo - hi
        stride <<= 1
    return a


def image_to_u8(path: Path | str) -> np.ndarray:
    path = Path(path)
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("L")
        image = image.resize((SIDE, SIDE), Image.Resampling.LANCZOS)
        return np.asarray(image, dtype=np.uint8).copy()


def make_measurements(image_u8: np.ndarray) -> list[int]:
    image = np.asarray(image_u8, dtype=np.int64)
    if image.shape != (SIDE, SIDE):
        raise ValueError(f"Expected a {SIDE}x{SIDE} grayscale image")
    if np.any(image < 0) or np.any(image > 255):
        raise ValueError("Image pixels must be in the uint8 range [0,255]")
    q11 = (image * Q11_ONE + 127) // 255
    coefficients = fwht_16384_int(q11.reshape(-1)) >> 7
    selected = coefficients[MASK]
    if selected.size != N_MEAS:
        raise AssertionError("Frozen mask did not select exactly 4096 coefficients")
    if np.any(selected < -(2**31)) or np.any(selected >= 2**31):
        raise OverflowError("Hadamard coefficient exceeds signed 32-bit range")
    return [int(value) & 0xFFFFFFFF for value in selected]


def signed_measurements(words: list[int] | np.ndarray) -> np.ndarray:
    values = np.asarray(words, dtype=np.uint64).reshape(-1)
    if values.size != N_MEAS:
        raise ValueError(f"Exactly {N_MEAS} measurement words are required")
    if np.any(values > 0xFFFFFFFF):
        raise ValueError("Measurement word outside uint32 range")
    signed = values.astype(np.int64)
    return np.where(signed >= 2**31, signed - 2**32, signed)


def direct_backprojection(words: list[int]) -> np.ndarray:
    """Zero-fill unmeasured coefficients and apply the normalized inverse FWHT."""
    coeff = np.zeros(N_PIXELS, dtype=np.int64)
    coeff[MASK] = signed_measurements(words)
    return (fwht_16384_int(coeff) >> 7).reshape(SIDE, SIDE)


def pixels_q11_to_u8(pixels: np.ndarray | list[int]) -> np.ndarray:
    values = np.asarray(pixels, dtype=np.int64).reshape(SIDE, SIDE)
    # Display conversion only; hardware Q5.11 result is retained unchanged.
    clipped = np.clip(values, 0, Q11_ONE)
    return ((clipped * 255 + Q11_ONE // 2) // Q11_ONE).astype(np.uint8)


def psnr_q11(reference_u8: np.ndarray, reconstructed_q11: np.ndarray | list[int]) -> float:
    reference = np.asarray(reference_u8, dtype=np.int64).reshape(SIDE, SIDE)
    reference_q11 = (reference * Q11_ONE + 127) // 255
    reconstructed = np.asarray(reconstructed_q11, dtype=np.int64).reshape(SIDE, SIDE)
    mse = float(np.mean((reference_q11 - reconstructed).astype(np.float64) ** 2))
    if mse == 0:
        return float("inf")
    return float(10.0 * np.log10((Q11_ONE * Q11_ONE) / mse))


def read_hex_words(path: Path, count: int, width: int = 32) -> list[int]:
    tokens: list[str] = []
    for line in Path(path).read_text(encoding="ascii").splitlines():
        line = line.split("//", 1)[0].split("#", 1)[0].strip()
        if line:
            tokens.extend(line.split())
    values = [int(token, 16) for token in tokens]
    limit = 1 << width
    if len(values) != count:
        raise ValueError(f"{Path(path).name}: found {len(values)} words; expected {count}")
    if any(value < 0 or value >= limit for value in values):
        raise ValueError(f"{Path(path).name}: value outside unsigned {width}-bit range")
    return values


def read_external_words(path: Path | str) -> list[int]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".mem", ".hex"):
        return read_hex_words(path, N_MEAS, 32)

    if suffix in (".npy", ".npz"):
        loaded = np.load(path, allow_pickle=False)
        if isinstance(loaded, np.lib.npyio.NpzFile):
            keys = [key for key in ("measurements", "y", "arr_0") if key in loaded.files]
            if not keys and len(loaded.files) == 1:
                keys = list(loaded.files)
            if not keys:
                loaded.close()
                raise ValueError("NPZ must contain measurements/y/arr_0 or exactly one array")
            values = np.asarray(loaded[keys[0]])
            loaded.close()
        else:
            values = np.asarray(loaded)
        if not np.issubdtype(values.dtype, np.integer):
            raise ValueError("External measurements must be integer S32.F11 values; float data requires explicit calibration")
        flat = values.reshape(-1).astype(np.int64)
    elif suffix in (".txt", ".csv"):
        raw = path.read_text(encoding="utf-8-sig")
        tokens: list[str] = []
        for line in raw.splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                tokens.extend(token for token in re.split(r"[,;\s]+", line) if token)
        flat = np.asarray([int(token, 10) for token in tokens], dtype=np.int64)
    else:
        raise ValueError("Supported measurement formats: .mem/.hex, .txt/.csv, .npy/.npz")

    if flat.size != N_MEAS:
        raise ValueError(f"Expected exactly {N_MEAS} measurement integers; got {flat.size}")
    if np.any(flat < -(2**31)) or np.any(flat > 0xFFFFFFFF):
        raise ValueError("Measurement outside signed int32 / uint32 bit-pattern range")
    return [int(value) & 0xFFFFFFFF for value in flat]


@dataclass
class Dataset:
    label: str
    kind: str
    words: list[int]
    image_u8: np.ndarray | None = None
    golden: list[int] | None = None
    source_path: str = ""
    provenance: dict[str, Any] = field(default_factory=dict)
    direct_q11: np.ndarray | None = None

    def __post_init__(self) -> None:
        signed_measurements(self.words)
        if self.golden is not None and len(self.golden) != N_PIXELS:
            raise ValueError(f"Golden vector must contain {N_PIXELS} Q5.11 pixels")
        if self.image_u8 is not None and np.asarray(self.image_u8).shape != (SIDE, SIDE):
            raise ValueError(f"Reference image must be {SIDE}x{SIDE}")
        self.direct_q11 = direct_backprojection(self.words)


def builtin_dataset(name: str) -> Dataset:
    if name not in KNOWN:
        raise ValueError(f"Unknown preset image: {name}")
    image_path = IMAGE_DIR / f"{name}.png"
    image = image_to_u8(image_path)

    if name in ("cat", "rocket"):
        words = read_hex_words(DATA / f"{name}_meas.mem", N_MEAS, 32)
        golden = read_hex_words(DATA / f"{name}_expected_final.mem", N_PIXELS, 16)
        # These assertions prove that the bundled reference images generate the
        # exact frozen Stage-7F measurement vectors, not merely similar images.
        if make_measurements(image) != words:
            raise AssertionError(f"Preset {name} no longer reproduces the frozen Stage-7F measurements")
        provenance = {
            "acquisition": "PC-generated Hadamard measurements from bundled grayscale image",
            "reference_image": str(image_path),
            "measurement_vector": f"frozen Stage-7F {name}_meas.mem",
            "golden_vector": f"frozen Stage-7F {name}_expected_final.mem",
            "golden_type": "Stage-7A/7F fixed-point 40x35 software golden",
            "bit_exact_reference_available": True,
        }
    else:
        words = make_measurements(image)
        golden = None
        provenance = {
            "acquisition": "PC-generated Hadamard measurements from bundled grayscale image",
            "reference_image": str(image_path),
            "measurement_vector": "generated locally using the frozen Stage-7F 128x128 operator",
            "golden_type": "not bundled; no bit-exact claim will be made",
            "bit_exact_reference_available": False,
        }

    return Dataset(
        label=PRESET_LABELS[name],
        kind="builtin",
        words=words,
        image_u8=image,
        golden=golden,
        source_path=str(image_path),
        provenance=provenance,
    )


def user_image_dataset(path: Path | str) -> Dataset:
    path = Path(path)
    image = image_to_u8(path)
    words = make_measurements(image)
    return Dataset(
        label=path.stem,
        kind="user_image",
        words=words,
        image_u8=image,
        golden=None,
        source_path=str(path),
        provenance={
            "acquisition": "PC-generated Hadamard measurements from user-supplied grayscale image",
            "original_file": str(path),
            "processing": "EXIF transpose if present; grayscale; LANCZOS resize to 128x128; Q5.11; FWHT >>> 7; frozen 4096-entry mask",
            "golden_type": "not generated in this GUI; do not claim bit-exact software-reference matching",
        },
    )


def external_measurement_dataset(
    path: Path | str,
    *,
    reference_path: Path | str | None = None,
    source_url: str = "",
    acquisition_type: str = "unverified",
    operator_confirmed: bool = False,
) -> Dataset:
    path = Path(path)
    if not operator_confirmed:
        raise ValueError("请先确认外部数据确实符合 Stage-7F 的 128x128 Hadamard/Q5.11/4096-mask 约定")
    image = image_to_u8(reference_path) if reference_path else None
    return Dataset(
        label=path.stem,
        kind="external_measurements",
        words=read_external_words(path),
        image_u8=image,
        golden=None,
        source_path=str(path),
        provenance={
            "acquisition": acquisition_type,
            "source_url": source_url.strip() or "not supplied",
            "operator_confirmed_compatible": True,
            "measurement_convention": "16384-point natural Sylvester Hadamard, arithmetic >>>7, fixed Stage-7F 4096-entry row-major mask, signed S32.F11",
            "reference_image": str(reference_path or ""),
            "golden_type": "not available; no bit-exact validation",
            "warning": "File length/format compatibility does not authenticate physical optical acquisition or the measurement operator.",
        },
    )


def write_mem(path: Path, words: list[int] | np.ndarray, width: int) -> None:
    digits = width // 4
    mask = (1 << width) - 1
    values = np.asarray(words).reshape(-1)
    Path(path).write_text("".join(f"{int(value) & mask:0{digits}x}\n" for value in values), encoding="ascii")


def save_grayscale(path: Path, image_u8: np.ndarray) -> None:
    Image.fromarray(np.asarray(image_u8, dtype=np.uint8).reshape(SIDE, SIDE), mode="L").save(path)
