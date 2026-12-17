"""Public RHC illustrations. Deliberately separate from FBK presence metrics."""
from concurrent.futures import ThreadPoolExecutor
import csv
import sys
import numpy as np
from engine import ROOT, load_rgb, save_rgb, sha, sanity, measure, backproject, iterative, show8
from weather import weather, LEVELS

EXAMPLES = ROOT / "examples"


def catalog():
    with (EXAMPLES / "index.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def original(row):
    x = load_rgb(EXAMPLES / "rhc" / (row["id"] + ".png"))
    if sha(x) != row["rgb_sha256"]:
        raise ValueError("RHC image checksum mismatch " + row["id"])
    return x


def strip_path(key, co):
    return EXAMPLES / "pairs" / (key + "_" + co + ".png")


def compute(item):
    row, co, verify = item
    key = row["id"]
    x = weather(original(row), key, co)
    y = measure(x)
    result = np.hstack([x, show8(backproject(y)), show8(iterative(y, "ista")), show8(iterative(y, "fista"))])
    path = strip_path(key, co)
    if verify or path.exists():
        from PIL import Image
        with Image.open(path) as im:
            if not np.array_equal(result, np.asarray(im)):
                raise ValueError(f"Image mismatch {path}")
    else:
        save_rgb(path, result)
    return key, co, sha(y), sha(result)


def main():
    print("S8V6", sanity(), flush=True)
    verify = "--verify" in sys.argv
    rows = catalog()
    for row in rows:
        original(row)
    items = [(r, c, verify) for r in rows if r["series"] == "1" for c in LEVELS]
    with ThreadPoolExecutor(5) as pool:
        records = list(pool.map(compute, items))
    path = EXAMPLES / "pairs.csv"
    if verify or path.exists():
        with path.open(encoding="utf-8", newline="") as f:
            if list(csv.reader(f))[1:] != [list(z) for z in records]:
                raise ValueError("Pair hash mismatch")
    else:
        with path.open("x", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id", "condition", "measurement_sha256", "strip_rgb_sha256"])
            w.writerows(records)
    print("PASS", len(rows), "RHC originals,", len(records), "four-panel comparisons")


if __name__ == "__main__":
    main()
