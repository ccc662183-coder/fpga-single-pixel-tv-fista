"""Frame-level binary presence. No ground truth is used for scoring the image."""

from math import sqrt, comb
from statistics import fmean
from typing import NamedTuple
from engine import METHODS

ABBR = {"input": "输入参考", "bp": "反投影", "ista": "TV-ISTA", "fista": "TV-FISTA"}
NAMES = {"input": "测量前图像", "bp": "直接反投影", "ista": "TV-ISTA", "fista": "TV-FISTA"}
SCENES = {
    "clean": "原始照片",
    "veil70": "均匀雾幕 70%",
    "veil50": "均匀雾幕 50%",
    "n32": "测量噪声 σ32",
    "mix50": "雾幕 50% + σ16",
    "real": "实拍雾天",
    "meas": "已有测量",
}


def ratio(k, n):
    return k / n if n else None


def show(v, fmt=".1%"):
    return format(v, fmt) if v is not None else "—"


def correct(row, m, th):
    return (row["m"][m]["score"] >= th) == row["truth"] if row["truth"] in (0, 1) else None


def wilson(k, n):
    if not n:
        return None, None
    z = 1.959963984540054
    r = k / n
    x = 1 + z * z / n
    a = (r + z * z / (2 * n)) / x
    b = z * sqrt(r * (1 - r) / n + z * z / (4 * n * n)) / x
    return max(0.0, a - b), min(1.0, a + b)


def counts(tp, fp, p, n):
    tn = n - fp
    fn = p - tp
    lo, hi = wilson(tp, p)
    return dict(
        total=p + n,
        pos=p,
        neg=n,
        tp=tp,
        fn=fn,
        fp=fp,
        tn=tn,
        recall=ratio(tp, p),
        fpr=ratio(fp, n),
        accuracy=ratio(tp + tn, p + n),
        precision=ratio(tp, tp + fp),
        f1=ratio(2 * tp, 2 * tp + fp + fn),
        balanced=(tp / p + tn / n) / 2 if p and n else None,
        recall_low=lo,
        recall_high=hi,
    )


def classify_pairs(pairs, threshold):
    pos = neg = tp = fp = 0
    for truth, s in pairs:
        if truth == 1:
            pos += 1
            if s >= threshold:
                tp += 1
        elif truth == 0:
            neg += 1
            if s >= threshold:
                fp += 1
    return counts(tp, fp, pos, neg)


def aggregate(rows, m, threshold):
    z = [(r["truth"], r["m"][m]) for r in rows if m in r["m"]]
    a = classify_pairs(((truth, rec["score"]) for truth, rec in z), threshold)
    a["no_label"] = len(z) - a["total"]
    for name in ["psnr", "ssim"]:
        q = [rec[name] for truth, rec in z if rec.get(name) is not None]
        a[name] = fmean(q) if q else None
    a["perfect"] = sum(int(rec.get("perfect", False)) for _, rec in z)
    a["quality_n"] = sum(rec.get("ssim") is not None for _, rec in z)
    return a


def paired(rows, th, a="fista", b="bp", truth=1):
    wins = losses = both = neither = 0
    for r in rows:
        if r["truth"] not in (0, 1) or (truth != None and r["truth"] != truth):
            continue
        if a not in r["m"] or b not in r["m"]:
            continue
        i = correct(r, a, th)
        j = correct(r, b, th)
        if i and j:
            both += 1
        elif i:
            wins += 1
        elif j:
            losses += 1
        else:
            neither += 1
    n = wins + losses
    # Exact two-sided binomial probability for discordant pairs. Correlated frames are not iid.
    p = (
        min(1.0, 2 * sum(comb(n, j) for j in range(min(wins, losses) + 1)) / (1 << n))
        if 0 < n < 950
        else (1.0 if n == 0 else None)
    )
    return dict(
        wins=wins,
        losses=losses,
        both=both,
        neither=neither,
        net=wins - losses,
        total=n + both + neither,
        discordant_p=p,
    )


def curves(rows, m, units=range(1, 101)):
    from bisect import bisect_left

    a = sorted(r["m"][m]["score"] for r in rows if m in r["m"] and r["truth"] == 1)
    b = sorted(r["m"][m]["score"] for r in rows if m in r["m"] and r["truth"] == 0)
    return [
        (u, counts(len(a) - bisect_left(a, u / 100.0), len(b) - bisect_left(b, u / 100.0), len(a), len(b)))
        for u in units
    ]


def classified(row, th, flag):
    y = row["truth"]
    ii = row["m"]
    if flag == "all":
        return True
    if flag == "positive":
        return y == 1
    if flag == "negative":
        return y == 0
    if flag == "unknown":
        return y not in (0, 1)
    if flag == "false":
        return y == 0 and ii["fista"]["score"] >= th
    if flag == "miss":
        return y == 1 and ii["fista"]["score"] < th
    if y != 1:
        return False
    if flag == "win":
        return ii["fista"]["score"] >= th > ii["bp"]["score"]
    if flag == "loss":
        return ii["bp"]["score"] >= th > ii["fista"]["score"]
    if flag == "solo":
        return ii["fista"]["score"] >= th > max(ii["ista"]["score"], ii["bp"]["score"])
    if flag == "rev":
        return ii["ista"]["score"] >= th > ii["fista"]["score"]
    if flag == "both":
        return ii["bp"]["score"] >= th and ii["fista"]["score"] >= th
    raise ValueError(flag)
