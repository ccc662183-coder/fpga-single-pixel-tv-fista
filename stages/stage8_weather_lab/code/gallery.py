"""Public photo gallery. None of its frames contribute to FBK statistics."""
from PySide6.QtWidgets import QGridLayout, QLabel, QWidget
from examples_rhc import catalog, strip_path, EXAMPLES
from widgets import Drop, H, V, L, B, QPixmap, Qt, panel, QSizePolicy


from PySide6.QtGui import QPainter, QIcon
from PySide6.QtCore import QRect, QSize
from weather import LEVELS


class Picture(QLabel):
    def paintEvent(self, event):
        pix = self.pixmap()
        if pix.isNull():
            return
        side = min(512, self.width(), self.height())
        target = QRect((self.width()-side)//2, (self.height()-side)//2, side, side)
        painter = QPainter(self)
        painter.drawPixmap(target, pix)
        painter.end()


class Gallery:
    def __init__(self, page, pick):
        self.rows = catalog()
        self.filter = Drop({"series": "十档对照 · 12 张", "all": "全部原图 · 144 张",
                            "1": "标注有人 · 96 张", "0": "标注无人 · 48 张"}, 210)
        self.choice = Drop(w=190)
        self.info = L("", "hint")
        self.pictures = []
        self.names = ["原始照片", "模拟雨雾", "直接反投影", "TV-ISTA", "TV-FISTA"]
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, name in enumerate(self.names):
            picture = Picture()
            picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
            picture.setMinimumSize(170, 170)
            picture.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            title = L(name, "head")
            title.setFixedHeight(32)
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            container = panel(V(title, picture, gap=8, margin=10))
            grid.addWidget(container, 0, i)
            grid.setColumnStretch(i, 1)
            self.pictures.append((container, picture))
        self.grid = grid
        self.thumbs = QWidget()
        self.buttons = {}
        for co, param in LEVELS.items():
            button = B(str(param["t"]) + "%", lambda checked=False, c=co: pick(c), tip=co)
            button.setCheckable(True)
            button.setMinimumHeight(86)
            button.setIconSize(QSize(64,64))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.buttons[co] = button
        self.thumbs.setLayout(V(L("同一张照片的十档雨雾输入   ·   点击切换透射率", "head"), H(*self.buttons.values())))
        bar = H(L("RHC 室内照片", "head"), self.filter, self.choice,
                B("上一张", lambda: self.step(-1)), B("下一张", lambda: self.step(1)), None)
        layout = V(bar, self.info, gap=12, margin=12)
        layout.addLayout(grid, 1)
        layout.addWidget(self.thumbs)
        layout.addWidget(L("Pardamean 等 · RHC v1 · CC BY 4.0    /    图像缩放至 128 × 128，数字雨雾与 Q11 软件重建    /    独立示例，不计入 FBK 十组统计", "hint"))
        page.setLayout(layout)
        self.condition = "W06"
        self.filter.currentIndexChanged.connect(self.fill)
        self.choice.currentIndexChanged.connect(self.draw)
        self.fill()

    def fill(self):
        group = self.filter.currentData()
        self.choice.blockSignals(True)
        self.choice.clear()
        for row in self.rows:
            if group == "all" or group == row["count"] or (group == "series" and row["series"] == "1"):
                tag = "有人" if row["count"] == "1" else "无人"
                self.choice.addItem(row["id"] + "  ·  " + tag, row["id"])
        self.choice.blockSignals(False)
        self.draw()

    def step(self, delta):
        self.choice.setCurrentIndex((self.choice.currentIndex() + delta) % self.choice.count())

    def draw(self):
        key = self.choice.currentData()
        if not key:
            return
        strip = QPixmap(str(strip_path(key, self.condition)))
        show_series = not strip.isNull()
        self.thumbs.setVisible(show_series)
        if show_series:
            for co, button in self.buttons.items():
                icon = QPixmap(str(strip_path(key, co))).copy(0, 0, 128, 128)
                button.setIcon(QIcon(icon))
                button.setChecked(co == self.condition)
        self.info.setText(self.condition + "   /   三种重建共用同一份 25% 测量，TV 迭代均为 40 × 35。切换上方雨雾强度可对比同一张照片。"
                          if show_series else "此照片只收录原图。选择「十档对照」可查看雨雾输入及三种重建。")
        for i, (box, label) in enumerate(self.pictures):
            self.grid.setColumnStretch(i, int(i == 0 or show_series))
            box.setVisible(i == 0 or show_series)
            if i and not show_series:
                continue
            pix = strip.copy((i-1)*128, 0, 128, 128) if i else QPixmap(str(EXAMPLES / "rhc" / (key + ".png")))
            label.setPixmap(pix)
