"""Compact, numeric/graphical comparison of all labeled samples in a selected cohort."""

from widgets import *
from metrics import counts
from PySide6.QtCore import QPoint, Signal
from PySide6.QtWidgets import QAbstractButton


class Scoreboard(QWidget):
    def __init__(self, expanded=False):
        super().__init__()
        self.expanded = expanded
        self.rows = []
        self.th = LIMIT
        self.summary = {}
        self.title = "整组结果"
        self.setMinimumSize(640, 156 if not expanded else 192)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding if expanded else QSizePolicy.Policy.Fixed,
        )
        self.setToolTip(
            "检出率 = TP / 有人帧。有误报时显示误报数。准确率 = (TP + TN) / 已标注帧。未标注帧仅参与画质统计。"
        )

    def sizeHint(self):
        return QSize(840, 172 if not self.expanded else 212)

    def set_stats(self, rows, th, title="整组结果"):
        self.rows = rows
        self.th = th
        self.title = title
        self.summary = {m: aggregate(rows, m, th) for m in METHODS}
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            self.draw(p)
        finally:
            p.end()

    def draw(self, p):
        w, h = self.width(), self.height()
        rounded(p, 0.5, 0.5, w - 1, h - 1, "white", 11, BORDER)
        if not self.summary:
            return
        z = self.summary["fista"]
        n = z["total"]
        label(p, (16, 4, max(148, w * 0.36), 28), self.title, 14, INK, True)
        unit = "时刻" if self.title.startswith("按时刻") else "帧"
        b = f"{len(self.rows)} {unit}    有人 {z['pos']}    无人 {z['neg']}"
        if z["no_label"]:
            b += "    未标注 " + str(z["no_label"])
        label(p, (w * 0.36, 4, w * 0.64 - 17, 28), b, 12, SOFT, False, AR)
        start = 34
        wide = self.expanded
        width = w - 24
        columns = ([.16,.12,.08,.22,.11,.09,.12,.10] if wide else [.193,.13,.10,.30,.145,.132])
        names = ["输入与算法","检出 / 有人","漏报","人员检出率","准确率","F1"]
        if wide:
            names.extend(["PSNR (dB)","SSIM"])
        self.has_fp = any(v["fp"] for v in self.summary.values())
        if self.has_fp:
            columns = [v * .90 for v in columns]
            columns.insert(4,.10)
            names.insert(4,"误报数")
        hs = 23 if wide else 21
        x = 12
        for j, (n0, t) in enumerate(zip(names, columns)):
            d = width * t
            label(p, (x + 2, start, d - 4, hs), n0, 12 if w > 820 else 11, SOFT, False, AL if j == 0 else AC)
            x += d
        step = (h - start - hs - 8) / 4
        for i, m in enumerate(METHODS):
            y = start + hs + i * step
            if not i or i < 3:
                line(p, 14, y, w - 14, y, "#EAF0F3")
            if m == "fista":
                rounded(p, 9, y, w - 18, step, "#E9F7F3", 5)
            v = self.summary[m]
            fg = TEAL if m == "fista" else INK
            q = [
                ABBR[m],
                (f"{v['tp']} / {v['pos']}" if v["pos"] else "—"),
                str(v["fn"]) if v["pos"] else "—",
                show(v["recall"]),
                show(v["accuracy"]),
                show(v["f1"], ".3f"),
                show(v["psnr"], ".2f"),
                show(v["ssim"], ".4f"),
            ]
            x = 12
            if self.has_fp:
                q.insert(4,str(v["fp"]))
            for j, t in enumerate(columns):
                d = width * t
                fs = 13 if w >= 820 else 12
                if j == 0:
                    rounded(p, x + 3, y + step * 0.22, 4, step * 0.56, COLORS[m], 2)
                    label(p, (x + 14, y, d - 16, step), q[j], fs, fg, True, AL)
                elif j == 3 and v["pos"]:
                    span = d - 67
                    yy = y + step / 2 - 3.5
                    rounded(p, x + 4, yy, span, 7, "#E2EBEF", 3)
                    if v["recall"]:
                        rounded(p, x + 4, yy, span * v["recall"], 7, COLORS[m], 3)
                    label(p, (x + d - 61, y, 57, step), q[j], fs, fg, True, AR)
                else:
                    label(p, (x + 2, y, d - 4, step), q[j], fs, fg, m == "fista", AC)
                x += d


class DeltaBox(QWidget):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.th = LIMIT
        self.v = {}
        self.mode = "bp"
        self.setMinimumWidth(242)
        self.setMaximumWidth(394)
        self.setMinimumHeight(155)
        self.setToolTip("只看同一批标注有人的帧。对比 TV-FISTA 与另一种重建的检出交集，分母不包含无人帧。")

    def set_stats(self, rows, th, other="bp"):
        self.rows = rows
        self.th = th
        self.mode = other
        self.v = paired(rows, th, "fista", other, 1)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            w = self.width()
            h = self.height()
            rounded(p, 0.5, 0.5, w - 1, h - 1, "white", 11, BORDER)
            if not self.v:
                return
            v = self.v
            other = ABBR[self.mode]
            label(p, (16, 5, w - 33, 27), "有人帧 · FISTA 与" + other, 14, INK, True)
            n = v["total"]
            wh = (w - 42) / 2
            hh = (h - 48) / 2
            pairs = [
                ("仅 FISTA 检出", "wins", GOOD),
                ("仅" + other + "检出", "losses", ("#904612", "#FFF0E2")),
                ("均检出", "both", UNKN),
                ("均漏报", "neither", UNKN),
            ]
            for j, (txt, key, (fg, bg)) in enumerate(pairs):
                x = 14 + (j % 2) * (wh + 12)
                y = 33 + (j // 2) * (hh + 5)
                rounded(p, x, y, wh, hh, bg, 7)
                label(p, (x + 3, y + 1, wh - 6, hh * 0.46), txt, 12 if w > 271 else 11, fg, False, AC)
                label(
                    p,
                    (x + 2, y + hh * 0.40, wh - 4, hh * 0.55),
                    str(v[key]) if n else "—",
                    17 if hh > 47 else 15,
                    fg,
                    True,
                    AC,
                )
        finally:
            p.end()


class ThresholdPlot(QWidget):
    change = Signal(int)

    def __init__(self, metric="recall"):
        super().__init__()
        self.metric_key = metric
        self.series = {}
        self.marker = round(LIMIT * 100)
        self.setMinimumSize(362, 186)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.active = False
        self.dragging = False
        self.setToolTip("横轴为统一阈值。单击或拖动曲线图定位。四种图像的分数和阈值均在 0 到 1 间。")

    def set_data(self, rows, th):
        self.series = {m: [z[self.metric_key] for t, z in curves(rows, m)] for m in METHODS}
        self.marker = round(th * 100)
        self.update()

    def plot_bounds(self):
        return (52, 71, self.width() - 77, self.height() - 111)

    def interact(self, e):
        left, top, w, h = self.plot_bounds()
        unit = max(1, min(100, 1 + round((e.position().x() - left) * 99 / w)))
        if top - 3 < e.position().y() < top + h + 12:
            self.change.emit(unit)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.dragging = True
            self.interact(e)

    def mouseMoveEvent(self, e):
        if self.dragging:
            self.interact(e)

    def mouseReleaseEvent(self, e):
        self.dragging = False

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            self.draw(p)
        finally:
            p.end()

    def draw(self, p):
        w, h = self.width(), self.height()
        rounded(p, 0.5, 0.5, w - 1, h - 1, "white", 10, BORDER)
        cap = "人员检出率" if self.metric_key == "recall" else "误报率"
        label(p, (17, 6, w - 120, 25), cap + "随统一阈值变化", 14, INK, True)
        label(p, (w - 125, 6, 107, 25), "阈值 %.2f" % (self.marker / 100), 13, TEAL, True, AR)
        left, top, d, span = self.plot_bounds()
        steps = 4 if span > 108 else 2
        for v in range(steps + 1):
            y = top + span * (1 - v / steps)
            line(p, left, y, left + d, y, "#DCE5E9")
            label(p, (3, y - 10, left - 10, 20), f"{v / steps:.0%}", 11, SOFT, False, AR)
        for v in [1, 20, 40, 60, 80, 100]:
            x = left + d * (v - 1) / 99
            label(p, (x - 22, top + span + 6, 44, 21), f"{v / 100:.2f}", 11, SOFT, False, AC)
        maps = [Qt.PenStyle.DashLine, Qt.PenStyle.DotLine, Qt.PenStyle.DashDotLine, Qt.PenStyle.SolidLine]
        xm = left + d * (self.marker - 1) / 99
        line(p, xm, top - 3, xm, top + span, "#6A8C9E", 1.1, Qt.PenStyle.DashLine)
        width = (w - 24) / 4
        found = False
        for i, m in enumerate(METHODS):
            c = COLORS[m]
            vals = self.series.get(m, [])
            x = 13 + i * width
            line(p, x + 2, 46, x + 22, 46, c, 2.4, maps[i])
            label(p, (x + 27, 33, width - 28, 26), ABBR[m], 12, c, True)
            if not vals or vals[0] is None:
                continue
            found = True
            path = QPainterPath()
            path.moveTo(left, top + span * (1 - vals[0]))
            for j, y in enumerate(vals[1:], 1):
                path.lineTo(left + d * j / 99, top + span * (1 - y))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col(c), 2.4 if m == "fista" else 1.8, maps[i]))
            p.drawPath(path)
            dot(p, xm, top + span * (1 - vals[self.marker - 1]), 3.5, c)
        if not found:
            label(p, (left, top, d, span), "没有对应标签", 13, SOFT, False, AC)


class ConditionsBoard(QWidget):
    choose = Signal(str)

    def __init__(self):
        super().__init__()
        self.stats = []
        self.cur = ""
        self.keys = []
        self.setMinimumHeight(114)
        self.setCursor(HAND)

    def set_data(self, groups, current, th):
        self.cur = current
        self.stats = [(c, {m: aggregate(rows, m, th) for m in METHODS}) for c, rows in groups]
        self.update()

    def mousePressEvent(self, e):
        for rect, key in self.keys:
            if rect.contains(e.position()):
                self.choose.emit(key)
                return

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            w = self.width()
            h = self.height()
            rounded(p, 0.5, 0.5, w - 1, h - 1, "white", 10, BORDER)
            label(p, (17, 5, 200, 25), "同组不同条件 · 检出率", 14, INK, True)
            label(
                p,
                (218, 5, w - 235, 25),
                "点击切换条件   /   各列独立统计，同一张照片不跨条件累计",
                12,
                SOFT,
                False,
                AR,
            )
            self.keys = []
            n = len(self.stats)
            if n == 0:
                return
            dw = (w - 24) / n
            for i, (k, s) in enumerate(self.stats):
                x = 12 + dw * i
                self.keys.append((QRectF(x, 34, dw - 4, h - 43), k))
                rounded(p, x + 2, 33, dw - 5, h - 45, "#E8F6F1" if k == self.cur else "#F6F9FB", 7)
                label(
                    p,
                    (x + 5, 34, dw - 11, 22),
                    CONDITION_NAMES[k],
                    12,
                    TEAL if k == self.cur else INK,
                    True,
                    AC,
                )
                for j, m in enumerate(METHODS[1:]):
                    yy = 56 + j * (h - 69) / 3
                    label(p, (x + 12, yy, dw * 0.5 - 5, (h - 69) / 3), ABBR[m], 12, COLORS[m], m == "fista")
                    label(
                        p,
                        (x + dw * 0.45, yy, dw * 0.55 - 16, (h - 69) / 3),
                        show(s[m]["recall"]),
                        12,
                        INK,
                        m == "fista",
                        AR,
                    )
        finally:
            p.end()
