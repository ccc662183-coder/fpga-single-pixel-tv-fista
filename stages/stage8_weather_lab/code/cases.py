"""Paired frame format, immutable benchmark groups and I/O for the desktop viewer."""

from pathlib import Path
import csv, json, io, gzip, re, hashlib, math, itertools, os
from statistics import fmean
import numpy as np
from engine import (
    ROOT,
    ASSETS,
    METHODS,
    filehash,
    load_rgb,
    sha,
    save_rgb,
    show8,
    vm,
    measure,
    quality,
    iterative,
    packed,
    backproject,
    check_y,
)
from metrics import NAMES, ABBR, SCENES, aggregate, paired, show
from reconstruction import record_image, CONDITIONS, seed_for
from collections import defaultdict

REPORTS = ROOT / "reports"
LOCK_SHA = "62c337e0677c933e035ae47acc63714c0097c0424b453a2bc8812e540aceb516"


def protocol():
    p = REPORTS / "protocol.json"
    if filehash(p) != LOCK_SHA:
        raise RuntimeError("正式参数文件未通过 SHA-256 校验。请从原始程序包恢复。")
    return json.loads(p.read_text(encoding="utf8"))


CFG = protocol()
LIMIT = CFG["threshold"]
MODE = CFG["preprocess"]
CONDITION_NAMES = {
    "clean": "原始照片",
    "veil70": "模拟雾幕 · T=70%",
    "veil50": "模拟雾幕 · T=50%",
    "mix50": "雾幕 T=50% + σ16",
    "n32": "测量噪声 · σ32",
    "meas": "外部测量",
    "board": "导入回读",
}
COHORTS = {
    "hold": "FBK 实验室 · 新时刻验证",
    "lab": "FBK 实验室 · 基准组",
    "static": "FBK · 复核开发组",
    "cal": "FBK · 单背景标定",
    "bank": "FBK · 多背景标定",
    "room": "RHC 室内 · 单人或空房",
    "coco": "COCO · 中等目标与无人",
    "fog": "Foggy Driving · 雾天街景",
    "chamber": "NASA 雾室 · 探索样本",
    "extra": "COCO · 补充样本",
    "room_dev": "RHC · 开发集",
    "coco_dev": "COCO · 开发集",
    "mine": "我的样本",
}
GROUP_TITLES = {
    "hold": "FBK 新时刻验证",
    "bank": "多背景标定",
    "static": "复核开发组",
    "cal": "空场标定",
    "lab": "FBK 实验室",
    "room": "RHC 室内",
    "coco": "COCO 常规",
    "fog": "实拍雾天",
    "chamber": "NASA 雾室",
    "extra": "COCO 补充",
    "room_dev": "RHC 开发",
    "coco_dev": "COCO 开发",
    "mine": "本地输入",
}
CREDITS = {
    "hold": "FBK TeV · LAB / Tao et al. (2015) · 限研究教学使用",
    "static": "FBK TeV · LAB / Tao et al. (2015) · 额外时刻，限研究教学使用",
    "lab": "FBK TeV · LAB / Tao et al. (2015) · 限研究教学使用",
    "room": "RHC · Pardamean et al. (2020) · CC BY 4.0 · 已缩放并重建",
    "fog": "ETH Zürich · Foggy Driving / Sakaridis et al. (2018) · 禁止分发照片",
    "coco": "COCO val2017 · Flickr / CC BY 2.0 标记 · 逐图来源见清单",
    "chamber": "NASA Langley / Sandia National Laboratories · 雾室实验 · 可见光相机",
    "mine": "本地导入 · 本程序不上传素材",
}
VIEWS = {
    "lab": {
        "all": "全部机位",
        "C1": "机位 1",
        "C2": "机位 2",
        "C3": "机位 3",
        "C4": "机位 4",
        "one": "单人 + 无人",
        "multi": "多人 + 无人",
    },
    "fog": {"all": "全部图像", "fine": "精细标注", "coarse": "粗略标注"},
    "coco": {"all": "全部样本", "color": "仅实际彩色", "grey": "三通道相同"},
    "extra": {
        "all": "全部补充",
        "color": "仅实际彩色",
        "grey": "三通道相同",
        "tiny": "小目标 + 无人",
        "large": "大目标 + 无人",
    },
    "chamber": {
        "all": "全部帧",
        "silhouette": "轮廓可辨 + 对照",
        "partial": "局部人体 + 对照",
        "unresolved": "标签不确定",
        "pao02": "人员试次",
        "fog17": "雾中对照",
        "baseline09": "无雾对照",
    },
}
VIEWS["coco_dev"] = dict(VIEWS["coco"])
VIEWS["hold"] = VIEWS["static"] = dict(VIEWS["lab"])
VIEWS["bank"] = VIEWS["cal"] = {k: v for k, v in VIEWS["lab"].items() if k in ("all", "C1", "C2", "C3", "C4")}
FLAGS = {
    "all": "浏览全部",
    "positive": "标注有人",
    "negative": "标注无人",
    "win": "FISTA 检出，反投影漏检",
    "loss": "反投影检出，FISTA 漏检",
    "solo": "三种重建仅 FISTA 检出",
    "rev": "ISTA 检出，FISTA 漏检",
    "miss": "FISTA 漏报",
    "false": "FISTA 误报",
    "both": "反投影和 FISTA 均检出",
    "unknown": "无可靠标签",
}


def cohort(r):
    if r.get("cohort"):
        return r["cohort"]
    if r.get("role") == "background":
        return "bank"
    if r.get("role") == "cal":
        return "cal"
    if r["split"] == "dev":
        return r["group"] + "_dev"
    if r["split"] in ("other", "control"):
        return "extra"
    return r["group"]


def group_view(rows, co, view="all"):
    if view == "all":
        return rows
    if co in ("lab", "static", "hold", "cal", "bank"):
        if view.startswith("C"):
            return [r for r in rows if int(r["camera"]) == int(view[1:])]
        if view == "one":
            return [r for r in rows if r["count"] < 2]
        if view == "multi":
            return [r for r in rows if r["count"] != 1]
    if co in ("coco", "coco_dev", "extra") and view in ("color", "grey"):
        return [r for r in rows if r["achromatic"] == (view == "grey")]
    if co == "extra":
        return [r for r in rows if r["sizebin"] in (view, "empty")]
    if co == "fog":
        return [r for r in rows if r["labels"] == view]
    if co == "chamber":
        if view in ("silhouette", "partial"):
            return [r for r in rows if r["visibility"] in (view, "control")]
        return [r for r in rows if view in (r["trial"], r["visibility"])]
    raise ValueError((co, view))


def event_rows(rows):
    events = defaultdict(list)
    for r in rows:
        events[(r["condition"], r["event"])].append(r)
    data = []
    for ev, frames in sorted(events.items()):
        if (
            len(frames) != 4
            or len({r["camera"] for r in frames}) != 4
            or len({r["truth"] for r in frames}) != 1
        ):
            raise ValueError("事件不完整")
        data.append(
            {
                "truth": frames[0]["truth"],
                "id": "event_%03d" % ev[1],
                "condition": ev[0],
                "m": {m: {"score": max(r["m"][m]["score"] for r in frames)} for m in METHODS},
            }
        )
    return data


def desc(row):
    g = row["group"]
    if g in ("lab", "static", "hold"):
        return "时刻 %03d  /  机位 %d  /  房间标注 %d 人" % (row["event"], row["camera"], row["count"])
    if g == "room":
        return "室内监控  /  " + row["date"][:4] + "." + row["date"][4:6] + "." + row["date"][6:8]
    if g == "coco":
        return (
            "COCO  /  "
            + row["id"].split("_")[-1]
            + ("  /  最高人框 %.1f px" % row["height128"] if row["truth"] else "  /  无人标注")
        )
    if g == "fog":
        return "实拍雾天  /  " + ("精细标注" if row["labels"] == "fine" else "粗略标注") + "  /  人与骑行者"
    if g == "chamber":
        return (
            row["trial"]
            + "  /  "
            + {
                "silhouette": "可辨轮廓",
                "partial": "局部人体",
                "control": "非人员试次",
                "unresolved": "人员状态不确定",
            }[row["visibility"]]
        )
    return row.get("title", row["id"])


def outcome(y, flag):
    if y is None:
        return "检出" if flag else "未检出"
    return ("检出" if y else "误报") if flag else ("漏报" if y else "正确排除")


def human_text(y):
    return {1: "标注有人", 0: "标注无人", None: "未定标签"}[y]


def pretty_psnr(method):
    return "∞" if method.get("perfect") else show(method.get("psnr"), ".2f")


def clean_cell(v):
    if isinstance(v, str) and v.lstrip().startswith(("+", "-", "=", "@", "\t", "\r")):
        return "'" + v
    return v


def write_csv(path, items):
    items = list(items)
    if not items:
        raise ValueError("没有可导出的记录")
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        c = csv.DictWriter(f, fieldnames=list(items[0]))
        c.writeheader()
        c.writerows({k: clean_cell(v) for k, v in row.items()} for row in items)


def flat_records(rows, th):
    for r in rows:
        base = {
            "cohort": cohort(r),
            "condition": r["condition"],
            "image_id": r["id"],
            "label": r["truth"],
            "threshold": th,
            "mode": "preset" if th == LIMIT else "exploratory",
            "t_pct": r.get("t"),
            "sigma_q11": r.get("sigma"),
            "seed": r.get("seed"),
            "gate": bool(r.get("gate", False)),
            "is_monochrome_source": r.get("achromatic", False) if r["group"] != "mine" else None,
            "y_sha256": r["meas_sha"],
            "source": r.get("title", r["id"]),
        }
        for m in METHODS:
            s = r["m"].get(m)
            fields = (
                [None] * 7
                if s is None
                else [
                    s["score"],
                    int(s["score"] >= th),
                    outcome(r["truth"], s["score"] >= th),
                    s.get("psnr"),
                    s.get("ssim"),
                    s.get("perfect"),
                    s.get("q_sha"),
                ]
            )
            base.update(
                {
                    m + "_" + n: v
                    for n, v in zip(
                        ["score", "alarm", "outcome", "psnr", "ssim", "perfect", "q_sha256"], fields
                    )
                }
            )
        yield base


def records(source):
    with gzip.open(source, "rt", encoding="utf8") as f:
        for line in f:
            yield json.loads(line)


def write_records(path, rows):
    with (
        path.open("wb") as fh,
        gzip.GzipFile(filename="", fileobj=fh, mode="wb", mtime=0, compresslevel=5) as o,
    ):
        for r in rows:
            o.write(
                (json.dumps(r, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode(
                    "utf8"
                )
            )


def uid(r):
    return r["condition"] + "/" + r["id"]


def valid_id(s):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,160}", s) or s in (".", ".."):
        raise ValueError("无效样本标识")
    return s


def labelling(s):
    v = str(s).strip().lower()
    if v in ("1", "有人", "person", "yes", "true", "positive", "pos", "occupied"):
        return 1
    if v in ("0", "无人", "empty", "no", "false", "negative", "neg", "vacant"):
        return 0
    if v in ("", "?", "unknown", "未标注", "none"):
        return None
    raise ValueError("标签需为 1、0 或空白")


def build_image_case(det, x, key, label=None, co="clean", title=""):
    from detector import score

    t, sd = CONDITIONS[co]
    h, images, raw, y = record_image(x, t, sd, key)
    h.update(condition=co, split="local", group="mine", truth=label, title=title or key)
    h["m"] = h.pop("methods")
    for m, img in images.items():
        boxes = det.predict(img, MODE)
        h["m"][m].update(boxes=boxes, score=score(boxes))
    return h, images, raw, y


def derive_y(r, ims):
    y = measure(ims["input"], r["sigma"], r["seed"])
    if sha(y) != r["meas_sha"]:
        raise RuntimeError("重新生成的测量与存档不一致，请核对图像与运行环境")
    return y


def rescore(det, r, images):
    """Synchronous inference for locally verified stored images."""
    from detector import score

    out = {}
    for m, im in images.items():
        b = det.predict(im, MODE)
        out[m] = {"boxes": b, "score": score(b)}
    return out
