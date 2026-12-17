"""Qt widgets for synchronized 128x128 image inspection and honest group statistics."""

from PySide6.QtCore import Qt, QPointF, QRectF, QSize, Signal, QEvent, QLineF
from PySide6.QtGui import (
    QPainter,
    QImage,
    QColor,
    QPen,
    QFont,
    QPainterPath,
    QBrush,
    QFontMetrics,
    QPolygonF,
    QLinearGradient,
    QPixmap,
    QIcon,
)
from PySide6.QtWidgets import (
    QWidget,
    QPushButton,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QFrame,
    QComboBox,
    QToolButton,
    QSizePolicy,
    QCheckBox,
    QSlider,
    QAbstractItemView,
    QToolTip,
)
import numpy as np
from cases import METHODS, ABBR, NAMES, pretty_psnr, show, outcome, MODE, LIMIT, CONDITION_NAMES
from metrics import aggregate, curves, paired

INK = "#142F42"
SOFT = "#526678"
BORDER = "#D7E0E8"
MUTED = "#758698"
TEAL = "#00776F"
COLORS = {"input": "#465F73", "bp": "#B45D1C", "ista": "#545CB3", "fista": "#00796F"}
MCOLORS = COLORS
GOOD = ("#05645D", "#DBF3EC")
WARN = ("#A13B22", "#FDE7DE")
UNKN = ("#456074", "#EDF2F6")
TINT = "#F0F5F8"
FAMILY = "Microsoft YaHei UI"
AC = Qt.AlignmentFlag.AlignCenter
AL = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
AR = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
NO = Qt.PenStyle.NoPen
HAND = Qt.CursorShape.PointingHandCursor
STYLE = """
* {font-family:"Microsoft YaHei UI","Microsoft YaHei","Segoe UI"; font-size:13px;color:#142F42;}
QMainWindow,QDialog,QWidget#body,QWidget#stack, QScrollArea{background:#F0F5F8;border:0;}
QWidget#top {background:#122D42;}
QWidget#panel {background:#FFFFFF;border:1px solid #D7E0E8;border-radius:11px;}
QLabel{background:transparent;border:0;}
QLabel#title{color:white;font-size:19px;font-weight:bold;}
QLabel#smalltop{color:#BDD2E3;font-size:12px;}
QLabel#head {font-weight:700;font-size:15px;}
QLabel#hint {color:#50687A;font-size:12px;}
QLabel#pill {color:#176B66;background:#DCF1EC;padding:4px 8px;border-radius:6px;font-weight:600;}
QLabel#mono{font-family:Consolas;font-size:13px;color:#53697B;}
QPushButton,QToolButton{border:1px solid #CEDBE4;background:white;border-radius:7px;padding:6px 11px;font-weight:500;}
QPushButton:hover,QToolButton:hover{background:#EFF7FA;border:1px solid #7F9CAE;}
QPushButton:pressed{background:#E0EBF2;}
QPushButton:focus,QComboBox:focus,QToolButton:focus{border:1px solid #26948C;}
QPushButton:disabled,QToolButton:disabled{color:#9FABBA;background:#EEF2F5;}
QPushButton#accent{background:#087970;color:white;border:1px solid #087970;font-weight:bold;}
QPushButton#primary{background:#66E0C4;color:#102E3B;border:1px solid #66E0C4;font-weight:bold;}
QPushButton#primary:hover{background:#87F0D8;border:1px solid #9CF1DA;}
QPushButton#primary:disabled{background:#537487;color:#C6D1DB;border-color:#537487;}
QPushButton#onDark{background:#213F55;color:#F2F8FC;border:1px solid #415B70;}
QPushButton#onDark:hover {background:#33586F;}
QPushButton#onDark:disabled{color:#88A2B4;}
QPushButton#flat{color:#35647B;border:0;background:transparent;padding:5px 6px;}
QPushButton#flat:hover{background:#E2EDF3;}
QPushButton#tab {background:transparent;border:1px solid transparent;color:#BED0DF;padding:7px 13px;font-weight:600;font-size:14px;}
QPushButton#tab:checked {background:#2B4A5E;color:white;border:1px solid #4B6A7A;}
QPushButton#tab:hover{color:white;}
QPushButton#arrow {font-size:17px;font-family:"Segoe UI";padding:1px 9px;}
QPushButton::menu-indicator{image:none;width:0;}
QComboBox{padding:5px 25px 5px 10px;background:#F8FAFC;border-radius:7px;border:1px solid #D4DEE6;selection-background-color:#DDF1ED;}
QComboBox::drop-down {width:23px;border:0;}
QComboBox::down-arrow{width:0;height:0;image:none;}
QComboBox:hover{border:1px solid #87A99F;}
QComboBox:disabled {color:#738697;background:#F1F5F7;}
QComboBox QAbstractItemView,QMenu{background:white;selection-background-color:#E0F4F0;selection-color:#123D45;border:1px solid #CEDBE4;outline:0;padding:4px;}
QMenu::item{padding:7px 24px 7px 10px;border-radius:4px;}
QMenu::item:selected{background:#E3F4EF;}
QMenu::separator{height:1px;background:#DDE5EB;margin:4px;}
QSlider::groove:horizontal {height:5px;border-radius:2px;background:#DCE5EB;}
QSlider::sub-page:horizontal {background:#11887A;border-radius:2px;}
QSlider::handle:horizontal {width:13px;background:white;border:2px solid #0B8076;margin:-6px 0;border-radius:8px;}
QCheckBox {spacing:6px;color:#34576A;}
QProgressBar {border:1px solid #CADADF;border-radius:6px;color:#172E41;text-align:center;background:white;font-weight:600;}
QProgressBar::chunk {background:#B3E4D9;border-radius:5px;}
QToolTip{color:#F4F7F8;background:#142E41;border:0;padding:6px;}
QScrollBar:vertical{width:10px;background:#E9F0F4;}
QScrollBar::handle:vertical{border-radius:4px;background:#C0CED9;min-height:36px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0px;}
"""


def font(px=13, bold=False, mono=False):
    f = QFont("Consolas" if mono else FAMILY)
    f.setPixelSize(round(px))
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


def col(c):
    return QColor(c)


def rounded(p, x, y, w, h, bg, rad=9, outline=None):
    p.setBrush(col(bg))
    p.setPen(QPen(col(outline), 1) if outline else NO)
    p.drawRoundedRect(QRectF(x, y, max(0, w), max(0, h)), rad, rad)


def label(p, rect, txt, fs=13, c=INK, bold=False, align=AL, mono=False, elide=True):
    p.setPen(col(c))
    f = font(fs, bold, mono)
    p.setFont(f)
    value = str(txt)
    if elide:
        value = QFontMetrics(f).elidedText(value, Qt.TextElideMode.ElideRight, max(0, int(rect[2]) - 1))
    p.drawText(QRectF(*rect), align, value)


def line(p, x0, y0, x1, y1, color=BORDER, stroke=1, style=Qt.PenStyle.SolidLine):
    p.setPen(QPen(col(color), stroke, style))
    p.drawLine(QLineF(x0, y0, x1, y1))


def dot(p, x, y, r, c):
    p.setBrush(col(c))
    p.setPen(NO)
    p.drawEllipse(QPointF(x, y), r, r)


def qpic(img):
    a = np.ascontiguousarray(img, dtype=np.uint8)
    return QImage(a.data, a.shape[1], a.shape[0], a.strides[0], QImage.Format.Format_RGB888).copy()


def iconpic():
    pm = QPixmap(80, 80)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rounded(p, 2, 2, 76, 76, "#17485C", 16)
    for y, line0 in enumerate(["1101", "1001", "0110", "1011"]):
        for x, u in enumerate(line0):
            rounded(p, 12 + 15 * x, 12 + 15 * y, 11, 11, "#7EF0D0" if u == "1" else "#417084", 2.7)
    p.end()
    return pm


def box(horizontal, *args, margin=0, gap=6):
    a = QHBoxLayout() if horizontal else QVBoxLayout()
    a.setSpacing(gap)
    a.setContentsMargins(*((margin,) * 4 if isinstance(margin, int) else margin))
    for x in args:
        if x is None:
            a.addStretch(1)
        elif isinstance(x, int):
            a.addSpacing(x)
        elif isinstance(x, (QHBoxLayout, QVBoxLayout)):
            a.addLayout(x)
        else:
            a.addWidget(x)
    return a


def H(*args, **kw):
    return box(True, *args, **kw)


def V(*args, **kw):
    return box(False, *args, **kw)


def panel(layout=None, style="panel"):
    f = QFrame()
    f.setObjectName(style)
    if layout:
        f.setLayout(layout)
    return f


def L(txt, style=None):
    w = QLabel(txt)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if style:
        w.setObjectName(style)
    return w


def B(txt, fn=None, style=None, tip=None):
    w = QPushButton(txt)
    w.setCursor(HAND)
    if fn:
        w.clicked.connect(fn)
    if style:
        w.setObjectName(style)
    if tip:
        w.setToolTip(tip)
    w.setMinimumHeight(31)
    return w


class Drop(QComboBox):
    def __init__(self, items=None, w=0, tip=""):
        super().__init__()
        self.setMinimumHeight(32)
        self.setCursor(HAND)
        self.setMaxVisibleItems(16)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if w:
            self.setMinimumWidth(w)
        if items:
            self.fill(items)
        if tip:
            self.setToolTip(tip)

    def fill(self, items, sel=None):
        old = self.blockSignals(True)
        self.clear()
        for x, t in items.items():
            self.addItem(t, x)
        idx = self.findData(sel)
        self.setCurrentIndex(max(0, idx))
        self.blockSignals(old)

    def wheelEvent(self, e):
        e.ignore()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = self.width() - 15
        y = self.height() / 2
        line(p, x - 4, y - 2, x, y + 2, "#4C6678", 1.5)
        line(p, x, y + 2, x + 4, y - 2, "#4C6678", 1.5)


class ImagePanel(QWidget):
    moved = Signal(float, float)
    magnify = Signal(int)
    opened = Signal()

    def __init__(self, method):
        super().__init__()
        self.m = method
        self.pic = None
        self.info = None
        self.y = None
        self.th = LIMIT
        self.zoom = 1
        self.center = (64.0, 64.0)
        self.display_boxes = True
        self.show_excluded = False
        self.hit = QRectF()
        self.setMinimumSize(205, 286)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName(NAMES[method])

    def put(self, img, info, y, th, captured=False):
        self.pic = qpic(img) if img is not None else None
        self.info = info
        self.y = y
        self.th = th
        self.captured = captured
        msg = "滚轮同步放大，双击查看四图。实线为达到阈值的保留框。"
        if info and "excluded" in info:
            msg += "\n复核排除了 %d 个候选框。橙色虚线只显示其中达到阈值的框。" % len(info["excluded"])
            for box, cnt, n in info["excluded"][:3]:
                msg += "\n复核前得分 %.3f，变化像素 %d/%d" % (box[0], cnt, n)
        self.setToolTip(msg)
        self.update()

    def mouseMoveEvent(self, e):
        if self.hit.contains(e.position()) and self.hit.width() > 0:
            a = (e.position().x() - self.hit.x()) / self.hit.width()
            b = (e.position().y() - self.hit.y()) / self.hit.height()
            self.moved.emit(a * 128, b * 128)

    def mouseDoubleClickEvent(self, e):
        self.opened.emit()

    def wheelEvent(self, e):
        if self.hit.contains(e.position()):
            self.magnify.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
        else:
            e.ignore()

    def paintEvent(self, e):
        p = QPainter(self)
        try:
            self.draw(p)
        finally:
            p.end()

    def draw(self, p):
        w = self.width()
        h = self.height()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        m = self.m
        c = MCOLORS[m]
        rounded(p, 0.5, 0.5, w - 1, h - 1, "#FFFFFF", 11, "#90C9BA" if m == "fista" else BORDER)
        rounded(p, 13, 13, 4, 16, c, 2)
        name = NAMES[m]
        if m == "fista" and getattr(self, "captured", False):
            name = "回读 · FISTA"
        label(p, (24, 3, w - 100, 35), name, 15, c, True)
        badge = "参考输入" if m == "input" else "零填充" if m == "bp" else "40 × 35"
        label(p, (w - 79, 4, 65, 34), badge, 12, SOFT, False, AR)
        size = int(min(w - 24, h - 125))
        left = (w - size) // 2
        top = 40 + (h - 125 - size) // 2
        self.hit = QRectF(left, top, size, size)
        rounded(p, 12, 39, w - 24, h - 123, "#F0F4F6", 6)
        if self.pic is None or self.info is None:
            label(
                p,
                (8, 52, w - 16, h - 142),
                "未提供测量前图像" if m == "input" else "没有匹配的样本",
                13,
                SOFT,
                False,
                AC,
            )
            label(p, (9, h - 71, w - 18, 38), "—", 19, SOFT, False, AC)
            return
        side = 128 / self.zoom
        a, b = [max(0, min(128 - side, t - side / 2.0)) for t in self.center]
        p.save()
        p.setClipRect(self.hit)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.drawImage(self.hit, self.pic, QRectF(a, b, side, side))
        sc = size / side
        if self.display_boxes:
            if self.show_excluded:
                for box, n, size in self.info.get("excluded", []):
                    score, x1, y1, x2, y2 = box
                    if score < self.th:
                        continue
                    rect = QRectF(left + (x1 - a) * sc, top + (y1 - b) * sc, (x2 - x1) * sc, (y2 - y1) * sc)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(col("#AB4A2B16"), 3, Qt.PenStyle.DashLine))
                    p.drawRect(rect)
                    p.setPen(QPen(col("#FFB250"), 1.8, Qt.PenStyle.DashLine))
                    p.drawRect(rect)
            for score, x1, y1, x2, y2 in reversed(self.info["boxes"]):
                if score < self.th:
                    continue
                xx, yy = left + (x1 - a) * sc, top + (y1 - b) * sc
                rect = QRectF(xx, yy, (x2 - x1) * sc, (y2 - y1) * sc)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(col("#A3102736"), 4))
                p.drawRect(rect)
                p.setPen(QPen(col("#66FFBB"), 2))
                p.drawRect(rect)
                if rect.width() > 25 and rect.height() > 28 and score == self.info["score"]:
                    xx = max(left, min(xx, left + size - 44))
                    yy = max(top, min(top + size - 19, yy - 18 if yy > top + 18 else yy))
                    rounded(p, xx, yy, 44, 18, "#093935", 2)
                    label(p, (xx, yy, 44, 18), f"{score:.2f}", 12, "#C2FFE8", True, AC, True)
        p.restore()
        score = self.info["score"]
        yes = score >= self.th
        state = outcome(self.y, yes)
        fg, bg = UNKN if self.y is None else GOOD if (bool(self.y) == yes) else WARN
        rounded(p, 12, h - 76, 72, 23, bg, 5)
        label(p, (12, h - 76, 72, 23), state, 12, fg, True, AC)
        msg = (
            "最高分  %.3f" % score if score else "无保留框" if self.info.get("excluded") else "最高分  <0.01"
        )
        if self.info.get("raw_score", score) > score and w >= 286:
            msg = "复核前 %.3f  →  %s" % (self.info["raw_score"], ("%.3f" % score if score else "无框"))
        label(p, (87, h - 79, w - 101, 29), msg, 13, INK, True, AR)
        yy = h - 44
        rounded(p, 13, yy, w - 26, 5, "#E4EBF0", 2)
        if score:
            rounded(p, 13, yy, (w - 26) * score, 5, c, 2)
        mark = 13 + (w - 26) * self.th
        line(p, mark, yy - 3, mark, yy + 8, "#324B5C", 1.6)
        if m == "input":
            text = "128 × 128  RGB   /   参考图"
        elif "ssim" not in self.info:
            text = "无参考图，画质指标不可用"
        else:
            text = "PSNR " + pretty_psnr(self.info) + " dB    SSIM " + show(self.info["ssim"], ".3f")
        label(p, (10, h - 34, w - 20, 28), text, 12, SOFT, False, AC)
