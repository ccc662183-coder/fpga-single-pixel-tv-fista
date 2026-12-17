"""Offline PC reconstruction. Y hashes are checked before, during, and after each paired test."""

from pathlib import Path
import time, csv, hashlib, json, sys, os, threading, random, io, traceback
import numpy as np
from PIL import Image
from engine import (
    METHODS,
    sha,
    filehash,
    packed,
    measure,
    backproject,
    iterative,
    load_rgb,
    show8,
    quality,
    save_rgb,
    target,
    sanity,
    check_y,
)
from concurrent.futures import ThreadPoolExecutor, as_completed

CONDITIONS = {"clean": (100, 0), "veil70": (70, 0), "veil50": (50, 0), "n32": (100, 32), "mix50": (50, 16)}


def seed_for(key):
    return int(hashlib.sha256(("stage8-rgb3540-noise:" + key).encode()).hexdigest()[:8], 16)


def record_image(x, t, sd, key, include_ref=True):
    ref = target(x, t)
    seed = seed_for(key)
    y = measure(ref, sd, seed)
    hdr = {
        "id": key,
        "t": t,
        "sigma": sd,
        "seed": seed,
        "rgb_sha": sha(x),
        "ref_sha": sha(ref),
        "meas_sha": sha(y),
        "methods": {"input": {"rgb_sha": sha(ref)}},
    }
    ims = {"input": ref}
    raw = {}
    for m in METHODS[1:]:
        q = backproject(y) if m == "bp" else iterative(y, m)
        qa = packed(q)
        img = show8(q)
        hdr["methods"][m] = {"q_sha": sha(qa), "rgb_sha": sha(img), **quality(ref, q)}
        raw[m] = qa
        ims[m] = img
        if hdr["meas_sha"] != sha(y):
            raise AssertionError("mutated Y")
    return hdr, ims, raw, y


def cache_one(root, src, row, cond):
    key = row["id"]
    folder = root / cond / key
    path = folder / "row.json"
    if path.exists():
        info = json.loads(path.read_text(encoding="utf8"))
        if info["rgb_sha"] != row["rgb_sha"] or info["condition"] != cond:
            raise ValueError("cache mismatch")
        return "reuse"
    x = load_rgb(src / (key + ".png"))
    if sha(x) != row["rgb_sha"]:
        raise ValueError(f"wrong source {key}")
    t, sd = CONDITIONS[cond]
    info, ims, raw, y = record_image(x, t, sd, key)
    info["condition"] = cond
    folder.mkdir(exist_ok=True, parents=True)
    np.savez_compressed(folder / "raw.npz", meas=y, **raw)
    for m in METHODS:
        save_rgb(folder / (m + ".png"), ims[m])
    tmp = folder / "row.tmp"
    tmp.write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    tmp.replace(path)
    return "done"


def subset(data, part):
    if part == "dev":
        return [r for r in data if r["split"] == "dev"]
    if part == "trial":
        return [r for r in data if r["split"] == "test" and r["group"] != "fog"]
    if part == "fog":
        return [r for r in data if r["group"] == "fog"]
    if part == "unseen":
        return [r for r in data if r["split"] in ("other", "control")]
    if part == "test":
        return [r for r in data if r["split"] == "test"]
    if part == "all":
        return data
    raise ValueError(part)


def read_row(path, src=None, full=False):
    hdr = json.loads((path / "row.json").read_text(encoding="utf8"))
    ims = {m: load_rgb(path / (m + ".png")) for m in METHODS}
    for m, x in ims.items():
        if sha(x) != hdr["methods"][m]["rgb_sha"]:
            raise ValueError(f"corrupt PNG {path}")
    if full:
        if src is not None:
            base = load_rgb(src / (hdr["id"] + ".png"))
            if sha(base) != hdr["rgb_sha"] or sha(target(base, hdr["t"])) != hdr["ref_sha"]:
                raise ValueError("input")
        with np.load(path / "raw.npz", allow_pickle=False) as obj:
            y = obj["meas"]
            check_y(y)
            if (
                sha(y) != hdr["meas_sha"]
                or sha(measure(ims["input"], hdr["sigma"], hdr["seed"])) != hdr["meas_sha"]
            ):
                raise ValueError("Y")
            for m in METHODS[1:]:
                a = obj[m]
                if sha(a) != hdr["methods"][m]["q_sha"] or not np.array_equal(
                    show8(a.transpose(1, 2, 0)), ims[m]
                ):
                    raise ValueError("Q11")
    return hdr, ims


if __name__ == "__main__":
    from argparse import ArgumentParser

    ap = ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument(
        "--sets", nargs="+", required=True, choices=["dev", "trial", "fog", "unseen", "test", "all"]
    )
    ap.add_argument("--conditions", nargs="+", required=True, choices=list(CONDITIONS))
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    data = json.loads((args.src / "manifest.json").read_text(encoding="utf8"))
    work = []
    for co in args.conditions:
        for part in args.sets:
            rows = subset(data, part)
            rows.sort(key=lambda r: (r["group"] != "room", hashlib.sha256(r["id"].encode()).hexdigest()))
            for r in rows:
                if co != "clean" and r["group"] == "fog":
                    continue
                work.append((r, co))
    if len(work) != len({(r["id"], c) for r, c in work}):
        raise ValueError("overlap")
    print("S8V6 baseline", sanity(), flush=True)
    # Import SSIM synchronously before starting threads.
    quality(np.zeros((128, 128, 3), np.uint8), np.zeros((128, 128, 3), np.int32))
    print("jobs", len(work), time.strftime("%Y-%m-%d %H:%M:%S"), flush=True)
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(cache_one, args.out, args.src, r, co): (r, co) for r, co in work}
        for i, future in enumerate(as_completed(futures), 1):
            r, co = futures[future]
            result = future.result()
            if i <= 4 or i % 20 == 0 or i == len(work):
                print(
                    i,
                    len(work),
                    co,
                    r["group"],
                    r["id"],
                    result,
                    "elapsed %.2fs" % (time.monotonic() - t0),
                    flush=True,
                )
    print("PASS reconstruction cache", len(work), flush=True)
