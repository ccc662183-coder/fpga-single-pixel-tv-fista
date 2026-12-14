#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-7F | AX7020 128x128 grayscale single-pixel imaging GUI."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

try:
    from PySide6.QtCore import Qt, QThread, Signal
    from PySide6.QtGui import QFont, QImage, QPixmap
    from PySide6.QtWidgets import (
        QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
        QFrame, QScrollArea, QLabel, QPushButton, QComboBox, QLineEdit,
        QProgressBar, QFileDialog, QPlainTextEdit, QTabWidget, QMessageBox,
        QCheckBox, QGridLayout, QSizePolicy,
    )
except ImportError:
    print("未安装 PySide6。请先执行：python -m pip install -r requirements.txt")
    raise SystemExit(1)

from scripts.image_pipeline import (
    DATA, KNOWN, PRESET_LABELS, MASK_SHA256, N_MEAS, N_PIXELS,
    Dataset, builtin_dataset, user_image_dataset, external_measurement_dataset,
    pixels_q11_to_u8, save_grayscale, write_mem, signed_measurements,
)
from scripts.board_session import (
    BAUD, UserCancelled, ping_board, run_board_session,
)

ROOT = Path(__file__).resolve().parent
STYLE = r"""
QWidget {background:#f5f7fa;color:#172633;font-family:"Microsoft YaHei","Microsoft JhengHei",sans-serif;font-size:10pt;}
QMainWindow {background:#f5f7fa;}
QFrame#topBar {background:white;border-bottom:1px solid #e0e6ec;}
QFrame#panel, QFrame#imageCard, QFrame#metric {background:white;border:1px solid #e2e8ee;border-radius:10px;}
QFrame#imageCard QLabel,QFrame#metric QLabel {background:transparent;border:none;}
QLabel#header {font-size:20pt;font-weight:700;color:#12283b;}
QLabel#eyebrow {font-size:9pt;color:#547083;}
QLabel#subHeader {font-size:11pt;font-weight:700;color:#102f40;}
QLabel#field {font-size:9pt;font-weight:600;color:#4c6575;}
QLabel#value {font-size:17pt;font-weight:700;color:#133a4d;}
QLabel#hint {font-size:9pt;color:#607789;}
QLabel#imageLabel {color:#70828e;background:#f8fafb;border:1px dashed #cfdae3;border-radius:6px;}
QPushButton {background:white;color:#173344;border:1px solid #cbd7df;padding:8px 10px;border-radius:7px;font-weight:600;}
QPushButton:hover {background:#eaf3f7;border-color:#94b5c4;}
QPushButton:disabled {color:#a9b6c0;background:#f2f5f7;border-color:#e5eaef;}
QPushButton#primary {background:#14617c;color:white;border:1px solid #14617c;font-weight:700;}
QPushButton#primary:hover {background:#0b4e67;}
QPushButton#danger {color:#a33d3d;border-color:#dfb9b9;}
QLineEdit,QComboBox {background:white;color:#172633;border:1px solid #cbd7df;padding:7px;border-radius:6px;min-height:20px;}
QLineEdit:focus,QComboBox:focus {border:1px solid #15708c;}
QPlainTextEdit {background:#0f2532;color:#e6f1f5;font-family:Consolas,"Microsoft YaHei",monospace;font-size:9pt;border:0;border-radius:7px;padding:9px;}
QProgressBar {background:#e9f0f3;border-radius:6px;min-height:13px;text-align:center;color:#173344;}
QProgressBar::chunk {background:#1687a2;border-radius:6px;}
QTabWidget::pane {border:0;background:#f5f7fa;}
QTabBar::tab {background:#e9eff3;padding:10px 19px;color:#3f5b6c;border:1px solid #dbe4eb;}
QTabBar::tab:selected {background:white;color:#0e607a;border-bottom:2px solid #0e607a;}
QCheckBox {spacing:7px;}
"""


def label(text: str, style: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if style:
        widget.setObjectName(style)
    widget.setWordWrap(wrap)
    return widget


def vertical(gap: int = 9) -> QVBoxLayout:
    layout = QVBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(gap)
    return layout


def horizontal(gap: int = 9) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(gap)
    return layout


class Worker(QThread):
    progress_changed = Signal(str, int)
    completed = Signal(object)
    failed = Signal(str)
    stopped = Signal(str)

    def __init__(self, mode: str, dataset: Dataset | None, port: str, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.dataset = dataset
        self.port = port
        self._stop_requested = False

    def stop(self) -> None:
        self._stop_requested = True

    def run(self) -> None:
        try:
            import serial
            self.progress_changed.emit(f"打开 {self.port}，{BAUD:,} bps，8N1", 1)
            with serial.Serial(
                self.port, BAUD, bytesize=8, parity="N", stopbits=1,
                timeout=0.05, write_timeout=5.0,
            ) as ser:
                time.sleep(0.2)
                ser.reset_input_buffer()
                if self._stop_requested:
                    raise UserCancelled("已取消")
                if self.mode == "ping":
                    result = ping_board(ser, BAUD)
                    self.progress_changed.emit("SP7F v1 固件及 UART 连接核验通过", 100)
                    self.completed.emit(result)
                    return
                if self.dataset is None:
                    raise ValueError("尚未载入测量数据")
                result = run_board_session(
                    ser,
                    self.dataset,
                    BAUD,
                    compute_timeout=90.0,
                    progress=lambda message, value: self.progress_changed.emit(message, value),
                    cancelled=lambda: self._stop_requested,
                )
            self.completed.emit(result)
        except UserCancelled as exc:
            self.stopped.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class ImageCard(QFrame):
    def __init__(self, title: str, desc: str, image_size: int = 205):
        super().__init__()
        self.setObjectName("imageCard")
        self.image_size = image_size
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 9, 10, 9)
        layout.setSpacing(5)
        layout.addWidget(label(title, "subHeader"))
        description = label(desc, "hint", True)
        description.setMaximumHeight(34)
        layout.addWidget(description)
        self.image = label("暂无数据", "imageLabel")
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setFixedSize(image_size, image_size)
        self.image.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        layout.addWidget(self.image, alignment=Qt.AlignHCenter)
        self.footer = label("128 × 128 灰度", "hint")
        self.footer.setAlignment(Qt.AlignRight)
        layout.addWidget(self.footer)

    def set_data(self, grayscale: np.ndarray | None, empty_text: str = "暂无数据") -> None:
        if grayscale is None:
            self.image.setPixmap(QPixmap())
            self.image.setText(empty_text)
            return
        array = np.ascontiguousarray(np.asarray(grayscale, dtype=np.uint8).reshape(128, 128))
        qimage = QImage(array.data, 128, 128, 128, QImage.Format_Grayscale8).copy()
        pixmap = QPixmap.fromImage(qimage).scaled(
            self.image_size, self.image_size, Qt.KeepAspectRatio, Qt.FastTransformation
        )
        self.image.setText("")
        self.image.setPixmap(pixmap)


class Metric(QFrame):
    def __init__(self, title: str, default: str = "—"):
        super().__init__()
        self.setObjectName("metric")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 10, 13, 10)
        layout.setSpacing(5)
        layout.addWidget(label(title, "hint"))
        self.value = label(default, "value")
        self.value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.value)

    def update_value(self, value: str) -> None:
        self.value.setText(str(value))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Stage-7F | AX7020 128×128 灰度单像素成像")
        self.resize(1580, 980)
        self.setMinimumSize(1280, 800)
        self.dataset: Dataset | None = None
        self.result: dict[str, Any] | None = None
        self.worker: Worker | None = None
        self.last_export: Path | None = None
        self._make_ui()
        self._list_ports()
        self._load_dataset()

    def _panel(self, header: str) -> QFrame:
        panel = QFrame()
        panel.setObjectName("panel")
        layout = vertical(10)
        layout.setContentsMargins(15, 13, 15, 14)
        panel.setLayout(layout)
        layout.addWidget(label(header, "subHeader"))
        return panel

    def _field(self, text: str) -> QLabel:
        return label(text, "field")

    def _append(self, message: str) -> None:
        timestamp = dt.datetime.now().strftime("%H:%M:%S")
        self.log.appendPlainText(f"[{timestamp}] {message}")

    def _set_state(self, text: str, ok: bool = False) -> None:
        self.state_badge.setText(text)
        if ok:
            foreground, background = "#22704d", "#e5f5ed"
        else:
            foreground, background = "#19637b", "#e7f3f7"
        self.state_badge.setStyleSheet(
            f"color:{foreground};background:{background};border-radius:13px;"
            "padding:7px 15px;font-weight:700;"
        )

    def _make_ui(self) -> None:
        container = QWidget()
        self.setCentralWidget(container)
        outer = vertical(0)
        container.setLayout(outer)

        top = QFrame()
        top.setObjectName("topBar")
        bar = horizontal(10)
        bar.setContentsMargins(18, 10, 18, 10)
        title_layout = vertical(4)
        title_layout.addWidget(label("FPGA 单像素成像重建系统", "header"))
        title_layout.addWidget(label(
            "Stage-7F GUI  |  AX7020 · 128×128 灰度 · Hadamard 25% · TV-FISTA 40×35",
            "eyebrow",
        ))
        bar.addLayout(title_layout, 1)
        self.state_badge = label("等待连接")
        self.state_badge.setStyleSheet(
            "color:#19637b;background:#e7f3f7;border-radius:13px;padding:7px 15px;font-weight:700;"
        )
        bar.addWidget(self.state_badge, alignment=Qt.AlignVCenter)
        top.setLayout(bar)
        outer.addWidget(top)

        workspace = horizontal(10)
        workspace.setContentsMargins(12, 10, 12, 8)
        outer.addLayout(workspace, 1)

        self.leftscroll = QScrollArea()
        self.leftscroll.setFrameShape(QFrame.NoFrame)
        self.leftscroll.setWidgetResizable(True)
        self.leftscroll.setFixedWidth(330)
        left = QWidget()
        left_layout = vertical(12)
        left_layout.setContentsMargins(0, 0, 5, 0)
        left.setLayout(left_layout)
        self.leftscroll.setWidget(left)
        workspace.addWidget(self.leftscroll)

        # 01 data source: exactly the three requested modes.
        source = self._panel("01  数据来源")
        source_layout = source.layout()
        self.source_type = QComboBox()
        self.source_type.addItems(["预设照片", "本机照片", "实验数据"])
        source_layout.addWidget(self._field("数据模式"))
        source_layout.addWidget(self.source_type)

        self.preset = QComboBox()
        for name in KNOWN:
            self.preset.addItem(PRESET_LABELS[name], name)
        source_layout.addWidget(self._field("预设灰度照片"))
        source_layout.addWidget(self.preset)

        self.path_box = QLineEdit()
        self.path_box.setPlaceholderText("请选择本机图片或 4096 点测量文件")
        self.path_box.setReadOnly(True)
        path_row = horizontal(6)
        path_row.addWidget(self.path_box, 1)
        self.browse = QPushButton("浏览…")
        path_row.addWidget(self.browse)
        self.path_widget = QWidget()
        self.path_widget.setLayout(path_row)
        source_layout.addWidget(self.path_widget)

        self.exturl = QLineEdit()
        self.exturl.setPlaceholderText("论文 DOI / 数据集 URL（建议填写）")
        self.acquisition = QComboBox()
        self.acquisition.addItems([
            "未核验来源",
            "第三方真实光学测量（待独立核验）",
            "第三方模拟测量",
            "其他研究来源",
        ])
        self.reference_path = QLineEdit()
        self.reference_path.setReadOnly(True)
        self.reference_path.setPlaceholderText("可选：对应的参考图像")
        self.reference_browse = QPushButton("选参考")
        reference_row = horizontal(6)
        reference_row.addWidget(self.reference_path, 1)
        reference_row.addWidget(self.reference_browse)
        self.reference_widget = QWidget()
        self.reference_widget.setLayout(reference_row)
        self.confirm = QCheckBox("已确认符合 Stage-7F 的 128×128 Hadamard/Q5.11/4096 掩码约定")
        self.external_fields = [self.exturl, self.acquisition, self.reference_widget, self.confirm]
        for widget in self.external_fields:
            source_layout.addWidget(widget)

        self.loadbtn = QPushButton("载入 / 生成测量数据")
        self.loadbtn.setObjectName("primary")
        source_layout.addWidget(self.loadbtn)
        source_layout.addWidget(label(
            "照片模式：PC 生成 4096 个测量值；实验数据模式：导入 4096 个整数测量值。",
            "hint", True,
        ))
        left_layout.addWidget(source)

        # 02 board connection.
        connection = self._panel("02  开发板连接")
        connection_layout = connection.layout()
        connection_layout.addWidget(self._field("串口端口"))
        port_row = horizontal(7)
        self.port = QComboBox()
        self.port.setEditable(True)
        self.port.setMinimumWidth(145)
        self.port.setCurrentText("COM10")
        port_row.addWidget(self.port, 1)
        self.refresh = QPushButton("刷新")
        port_row.addWidget(self.refresh)
        connection_layout.addLayout(port_row)
        connection_layout.addWidget(self._field("通信参数"))
        connection_layout.addWidget(label("1,000,000 bps · 8N1 · PL 50 MHz · 3.3 V TTL", "hint"))
        button_row = horizontal(7)
        self.ping = QPushButton("测试板级连接")
        button_row.addWidget(self.ping)
        self.runbtn = QPushButton("运行 40 轮 FPGA 重建")
        self.runbtn.setObjectName("primary")
        button_row.addWidget(self.runbtn, 1)
        connection_layout.addLayout(button_row)
        connection_layout.addWidget(label(
            "必须识别 SP7F v1 固件后才会发送 4096 个测量值。运行前关闭 UART Studio。",
            "hint", True,
        ))
        left_layout.addWidget(connection)

        # 03 status and export.
        task = self._panel("03  任务状态")
        task_layout = task.layout()
        self.phase = label("待机：尚未执行 FPGA 计算", "hint", True)
        task_layout.addWidget(self.phase)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        task_layout.addWidget(self.progress)
        task_buttons = horizontal(7)
        self.cancelbtn = QPushButton("取消任务")
        self.cancelbtn.setObjectName("danger")
        self.cancelbtn.setEnabled(False)
        self.exportbtn = QPushButton("导出实验记录")
        self.exportbtn.setEnabled(False)
        task_buttons.addWidget(self.cancelbtn)
        task_buttons.addWidget(self.exportbtn, 1)
        task_layout.addLayout(task_buttons)
        task_layout.addWidget(label(
            "实测记录包含 JSON、PNG、Q11 原始像素、测量值、CSV 指标和 SHA256。",
            "hint", True,
        ))
        left_layout.addWidget(task)

        info = self._panel("实验标记")
        info_layout = info.layout()
        info_layout.addWidget(label("软件参考结果 ≠ FPGA 实测结果", "subHeader"))
        info_layout.addWidget(label(
            "Cat 和 Rocket 含冻结的 Stage-7F 黄金向量，可逐像素比较。Moon、Text 和本机图片不含独立黄金向量；"
            "实验数据模式也不自动生成黄金图，不得据此声称 bit-exact。",
            "hint", True,
        ))
        left_layout.addWidget(info)
        left_layout.addStretch(1)

        # Right workspace.
        right = QWidget()
        right_layout = vertical(12)
        right.setLayout(right_layout)
        workspace.addWidget(right, 1)

        image_grid = QGridLayout()
        image_grid.setContentsMargins(2, 2, 2, 2)
        image_grid.setHorizontalSpacing(8)
        image_grid.setVerticalSpacing(8)
        self.original = ImageCard("输入 / 参考图像", "预设照片、本机照片或实验参考图像")
        self.direct = ImageCard("直接反投影", "4096 个系数零填充后的逆 Hadamard 结果")
        self.board = ImageCard("FPGA 实际重建", "仅显示真实 AX7020 UART 回读的 16384 个像素")
        self.golden = ImageCard("冻结软件黄金参考", "仅对提供独立黄金向量的预设图像显示")
        for index, card in enumerate((self.original, self.direct, self.board, self.golden)):
            image_grid.addWidget(card, index // 2, index % 2)
        image_grid.setColumnStretch(0, 1)
        image_grid.setColumnStretch(1, 1)
        image_widget = QWidget()
        image_widget.setLayout(image_grid)

        self.tabs = QTabWidget()
        right_layout.addWidget(self.tabs, 1)
        visuals = QScrollArea()
        visuals.setWidgetResizable(True)
        visuals.setFrameShape(QFrame.NoFrame)
        visuals.setWidget(image_widget)
        self.tabs.addTab(visuals, "图像对比")

        data_tab = QWidget()
        data_layout = vertical(12)
        data_layout.setContentsMargins(5, 12, 8, 5)
        data_tab.setLayout(data_layout)
        fixed = self._panel("固定硬件计算配置")
        fixed.layout().addWidget(label(
            "128×128 灰度图  |  16384 像素  |  4096 个自然 Hadamard 系数  |  "
            "W=H16384/128  |  signed S32.F11  |  25% 固定掩码",
            "hint", True,
        ))
        data_layout.addWidget(fixed)
        self.metadata = QPlainTextEdit()
        self.metadata.setReadOnly(True)
        data_layout.addWidget(self.metadata, 1)
        self.tabs.addTab(data_tab, "数据与协议")

        log_tab = QWidget()
        log_layout = vertical(12)
        log_tab.setLayout(log_layout)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        log_layout.addWidget(self.log)
        self.tabs.addTab(log_tab, "运行日志")

        footer = self._panel("硬件实测指标")
        metric_grid = QGridLayout()
        metric_grid.setHorizontalSpacing(9)
        metric_grid.setVerticalSpacing(9)
        self.metrics: dict[str, Metric] = {}
        metric_defs = [
            ("match", "黄金像素匹配"),
            ("psnr", "PSNR（相对参考图）"),
            ("core", "PL 核心时间"),
            ("cycles", "PL 计算周期"),
            ("link", "测量装载 / 结果回读"),
            ("total", "端到端时间"),
        ]
        for index, (key, description) in enumerate(metric_defs):
            metric = Metric(description)
            self.metrics[key] = metric
            metric_grid.addWidget(metric, index // 3, index % 3)
        footer.layout().addLayout(metric_grid)
        right_layout.addWidget(footer)

        self.source_type.currentIndexChanged.connect(self._mode_changed)
        self.preset.currentIndexChanged.connect(self._invalidate)
        self.browse.clicked.connect(self._browse)
        self.reference_browse.clicked.connect(self._browse_reference)
        self.confirm.stateChanged.connect(self._invalidate)
        self.exturl.editingFinished.connect(self._invalidate)
        self.acquisition.currentIndexChanged.connect(self._invalidate)
        self.loadbtn.clicked.connect(self._load_dataset)
        self.refresh.clicked.connect(self._list_ports)
        self.ping.clicked.connect(lambda: self._start("ping"))
        self.runbtn.clicked.connect(lambda: self._start("run"))
        self.cancelbtn.clicked.connect(self._cancel)
        self.exportbtn.clicked.connect(self._choose_export)
        self._mode_changed()

    def _invalidate(self, *_args) -> None:
        self.dataset = None
        self.result = None
        self.exportbtn.setEnabled(False)
        self.original.set_data(None, "尚未载入图像")
        self.direct.set_data(None, "尚未生成直接反投影")
        self.board.set_data(None, "尚未运行 FPGA")
        self.golden.set_data(None, "没有独立黄金向量")
        for metric in self.metrics.values():
            metric.update_value("—")
        self.progress.setValue(0)
        self._set_state("未载入数据")

    def _mode_changed(self, *_args) -> None:
        mode = self.source_type.currentIndex()
        self.preset.setVisible(mode == 0)
        self.path_widget.setVisible(mode != 0)
        for widget in self.external_fields:
            widget.setVisible(mode == 2)
        self._invalidate()

    def _browse(self) -> None:
        mode = self.source_type.currentIndex()
        if mode == 1:
            filename, _ = QFileDialog.getOpenFileName(
                self, "打开待重建灰度照片", "",
                "图像 (*.png *.jpg *.jpeg *.bmp *.tif *.tiff);;全部文件 (*)",
            )
        else:
            filename, _ = QFileDialog.getOpenFileName(
                self, "导入 4096 点实验测量向量", "",
                "测量数据 (*.mem *.hex *.csv *.txt *.npy *.npz);;全部文件 (*)",
            )
        if filename:
            self.path_box.setText(filename)
            self._invalidate()

    def _browse_reference(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "选择实验数据对应的参考图像", "",
            "图像 (*.png *.jpg *.jpeg *.bmp *.tif *.tiff);;全部文件 (*)",
        )
        if filename:
            self.reference_path.setText(filename)
            self._invalidate()

    def _load_dataset(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        try:
            mode = self.source_type.currentIndex()
            if mode == 0:
                preset_name = self.preset.currentData()
                dataset = builtin_dataset(str(preset_name))
            elif mode == 1:
                if not self.path_box.text().strip():
                    raise ValueError("请先选择本机照片")
                dataset = user_image_dataset(self.path_box.text().strip())
            else:
                if not self.path_box.text().strip():
                    raise ValueError("请先选择实验测量文件")
                dataset = external_measurement_dataset(
                    self.path_box.text().strip(),
                    reference_path=self.reference_path.text().strip() or None,
                    source_url=self.exturl.text(),
                    acquisition_type=self.acquisition.currentText(),
                    operator_confirmed=self.confirm.isChecked(),
                )

            self.dataset = dataset
            self.result = None
            self.exportbtn.setEnabled(False)
            self.original.set_data(dataset.image_u8, "没有关联的目标 / 参考图像")
            self.direct.set_data(pixels_q11_to_u8(dataset.direct_q11))
            self.board.set_data(None, "尚未执行真实 FPGA 计算")
            golden_image = pixels_q11_to_u8(dataset.golden) if dataset.golden is not None else None
            self.golden.set_data(golden_image, "没有独立软件黄金向量")
            for metric in self.metrics.values():
                metric.update_value("—")
            self.progress.setValue(0)

            signed = signed_measurements(dataset.words)
            metadata = {
                "数据集": dataset.label,
                "数据模式": dataset.kind,
                "来源路径": dataset.source_path,
                "图像尺寸": "128x128 灰度",
                "像素数": N_PIXELS,
                "测量数": len(dataset.words),
                "测量格式": "signed S32.F11 / uint32 two's-complement wire words",
                "Hadamard": "natural Sylvester FWHT16384; arithmetic right shift >>>7",
                "掩码": "mask_16384_rowmajor.mem; 4096/16384 = 25%",
                "掩码 SHA256": MASK_SHA256,
                "测量范围（signed int32）": [int(signed.min()), int(signed.max())],
                "黄金向量": "Stage-7F frozen golden available" if dataset.golden is not None else "not available; no bit-exact claim",
                "来源记录": dataset.provenance,
            }
            self.metadata.setPlainText(json.dumps(metadata, ensure_ascii=False, indent=2))
            self._set_state("测量数据已就绪", True)
            self._append(f"已载入：{dataset.label}；4096 个测量值；来源={dataset.kind}")
            if dataset.golden is None:
                self._append("提示：当前数据没有独立黄金向量；将核验固件、CRC、40轮完成及结果回读，不声明逐像素 bit-exact。")
        except Exception as exc:
            QMessageBox.warning(self, "数据无法载入", str(exc))
            self._append(f"载入失败：{type(exc).__name__}: {exc}")

    def _list_ports(self) -> None:
        current = self.port.currentText().strip() or "COM10"
        try:
            from serial.tools import list_ports
            ports = [item.device for item in list_ports.comports()]
        except ImportError:
            ports = []
        self.port.clear()
        for device in ports:
            self.port.addItem(device)
        if current not in ports:
            self.port.addItem(current)
        self.port.setCurrentText(current)
        self._append("串口扫描：" + (", ".join(ports) if ports else "未列出设备；可手动填写 COM10"))

    def _lock_controls(self, busy: bool) -> None:
        controls = [
            self.source_type, self.preset, self.path_box, self.browse, self.loadbtn,
            self.port, self.refresh, self.ping, self.runbtn, self.reference_browse,
            self.reference_path, self.exturl, self.acquisition, self.confirm,
        ]
        for widget in controls:
            widget.setEnabled(not busy)
        self.cancelbtn.setEnabled(busy)

    def _start(self, mode: str) -> None:
        if self.worker and self.worker.isRunning():
            return
        if mode == "run" and self.dataset is None:
            QMessageBox.warning(self, "缺少数据", "请先点击“载入 / 生成测量数据”。")
            return
        port = self.port.currentText().strip()
        if not port:
            QMessageBox.warning(self, "缺少端口", "请填写串口，例如 COM10。")
            return
        if mode == "run":
            self.result = None
            self.exportbtn.setEnabled(False)
            self.board.set_data(None, "FPGA 计算进行中")
            for metric in self.metrics.values():
                metric.update_value("—")
            self._append("开始真实 AX7020 FPGA 重建；PC 只生成/传输测量值，TV-FISTA 在 PL 执行。")
        self.progress.setValue(0)
        self.phase.setText("建立串口连接…")
        self._set_state("正在通信")
        self._lock_controls(True)
        self.worker = Worker(mode, self.dataset, port, self)
        self.worker.progress_changed.connect(self._progress)
        self.worker.completed.connect(self._completed)
        self.worker.failed.connect(self._failed)
        self.worker.stopped.connect(self._stopped)
        self.worker.start()

    def _progress(self, message: str, percent: int) -> None:
        self.phase.setText(message)
        self.progress.setValue(percent)
        self._append(message)

    def _completed(self, result: dict[str, Any]) -> None:
        self._lock_controls(False)
        if result.get("ping"):
            self._set_state("真实硬件连接成功", True)
            self._append(
                f"PASS: {result['firmware']}；AX7020 UART GET_STATUS={result['baud']:,} bps；128×128"
            )
            return

        self.result = result
        self.board.set_data(pixels_q11_to_u8(result["pixels"]))
        report = result["report"]
        if report["golden_available"]:
            self.metrics["match"].update_value(
                f"{report['golden_matched_pixels']}/{N_PIXELS}"
            )
        else:
            self.metrics["match"].update_value("无独立黄金值")

        psnr_value = report["psnr_db"]
        self.metrics["psnr"].update_value(
            "—" if psnr_value is None else ("∞ dB" if np.isinf(psnr_value) else f"{psnr_value:.2f} dB")
        )
        self.metrics["core"].update_value(f"{report['core_time_50mhz_s']:.3f} s")
        self.metrics["cycles"].update_value(f"{report['compute_cycles']:,}")
        self.metrics["link"].update_value(
            f"{report['load_time_s']:.3f} / {report['read_time_s']:.3f} s"
        )
        self.metrics["total"].update_value(f"{report['total_session_time_s']:.3f} s")

        if report["golden_available"] and not report["golden_bit_exact"]:
            self._set_state("硬件输出与黄金向量不一致")
            self._append(f"FAIL: {report['golden_mismatch_count']} 个像素与冻结黄金向量不符。")
        else:
            self._set_state("真实硬件重建完成", True)
            self._append(
                f"PASS: FPGA PL 完成 40×35 轮；回读 {N_PIXELS}/{N_PIXELS} 个像素；"
                f"周期={report['compute_cycles']:,}"
            )
            if report["golden_available"]:
                self._append(f"PASS: {N_PIXELS}/{N_PIXELS} 像素与冻结 Stage-7F 黄金向量完全一致。")
            else:
                self._append("说明：当前输入没有独立黄金向量，不声明逐像素 bit-exact。")

        self.exportbtn.setEnabled(True)
        try:
            safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", self.dataset.label if self.dataset else "dataset")[:36]
            target = ROOT / "results" / (dt.datetime.now().strftime("%Y%m%d_%H%M%S_") + safe_name)
            self._export(target)
            self._append("已自动保存本次结果与证据：" + str(target))
        except Exception as exc:
            self._append(f"自动导出失败，请点击导出按钮：{exc}")
        self.tabs.setCurrentIndex(0)

    def _failed(self, message: str) -> None:
        self._lock_controls(False)
        self._set_state("通信或验证失败")
        self.board.set_data(None, "通信或计算失败；没有有效的 FPGA 输出")
        self.phase.setText("失败：" + message)
        self._append("ERROR: " + message)
        QMessageBox.critical(
            self, "硬件通信失败",
            message + "\n\n请保留运行日志。下次运行会先核验 SP7F 固件并软复位计算核心。",
        )

    def _stopped(self, message: str) -> None:
        self._lock_controls(False)
        self._set_state("已取消")
        self.phase.setText(message)
        self._append("CANCELLED: " + message)

    def _cancel(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self._append("已请求取消；等待当前 UART 报文完成。")

    def _export(self, target: Path) -> None:
        if self.result is None or self.dataset is None:
            raise ValueError("没有可导出的 FPGA 实测数据")
        target.mkdir(parents=True, exist_ok=True)
        dataset = self.dataset
        output = self.result
        report = dict(output["report"])
        report["captured_local_time"] = dt.datetime.now().isoformat(timespec="seconds")
        report["evidence_origin"] = "real FPGA UART readback; not XSim and not PC-side TV-FISTA reconstruction"
        report["mask_sha256"] = MASK_SHA256
        if report.get("psnr_db") is not None and np.isinf(report["psnr_db"]):
            report["psnr_db"] = "Infinity"

        (target / "fpga_board_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        (target / "fpga_pixels_q11_le.bin").write_bytes(output["raw"])
        write_mem(target / "fpga_pixels_q11_s16.mem", output["pixels"], 16)
        write_mem(target / "measurements_q11_s32.mem", dataset.words, 32)
        save_grayscale(target / "direct_backprojection.png", pixels_q11_to_u8(dataset.direct_q11))
        save_grayscale(target / "fpga_reconstruction.png", pixels_q11_to_u8(output["pixels"]))
        if dataset.image_u8 is not None:
            save_grayscale(target / "input_or_reference.png", dataset.image_u8)
        if dataset.golden is not None:
            save_grayscale(target / "frozen_software_golden.png", pixels_q11_to_u8(dataset.golden))
            error = np.abs(
                np.asarray(output["pixels"], dtype=np.int64)
                - np.asarray(dataset.golden, dtype=np.int64)
            ).reshape(128, 128)
            save_grayscale(target / "golden_absolute_error.png", np.clip(error, 0, 255).astype(np.uint8))

        with (target / "metrics.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["metric", "value"])
            for key in (
                "dataset", "source_kind", "measurement_count", "pixel_count",
                "outer_iterations", "tv_inner_steps", "compute_cycles",
                "core_time_50mhz_s", "load_time_s", "read_time_s",
                "total_session_time_s", "golden_matched_pixels",
                "golden_mismatch_count", "psnr_db", "pixel_min", "pixel_max",
                "pixel_sum", "output_sha256",
            ):
                writer.writerow([key, report.get(key, "")])

        (target / "gui_console_log.txt").write_text(self.log.toPlainText() + "\n", encoding="utf-8")
        (target / "README_export_notes.txt").write_text(
            "Stage-7F 128x128 grayscale AX7020 FPGA reconstruction evidence\n"
            "fpga_reconstruction.png is decoded from the 16384 Q5.11 pixels read back from the real FPGA UART.\n"
            "direct_backprojection.png is a PC-side zero-filled inverse-Hadamard preview, not the TV-FISTA output.\n"
            "frozen_software_golden.png is included only when a frozen independent golden vector exists.\n"
            "The PC prepares and sends 4096 measurements; the 40x35 TV-FISTA reconstruction executes in FPGA PL.\n"
            "A compatible file format does not prove that external measurements were physically acquired.\n",
            encoding="utf-8",
        )
        manifest = []
        for file in sorted(target.iterdir()):
            if file.is_file():
                manifest.append(hashlib.sha256(file.read_bytes()).hexdigest() + "  " + file.name)
        (target / "SHA256SUMS.txt").write_text("\n".join(manifest) + "\n", encoding="utf-8")
        self.last_export = target

    def _choose_export(self) -> None:
        if self.result is None:
            return
        directory = QFileDialog.getExistingDirectory(
            self, "选择证据包保存目录", str(ROOT / "results")
        )
        if not directory:
            return
        target = Path(directory) / ("Stage7F_" + dt.datetime.now().strftime("%Y%m%d_%H%M%S"))
        try:
            self._export(target)
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", str(exc))
            return
        self._append("实验资料已导出：" + str(target))
        QMessageBox.information(self, "导出成功", f"完整实验记录已保存至：\n{target}")

    def closeEvent(self, event) -> None:
        if self.worker and self.worker.isRunning():
            QMessageBox.warning(self, "任务进行中", "请先取消任务，待 UART 报文结束后再关闭程序。")
            event.ignore()
        else:
            event.accept()


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setFont(QFont("Microsoft YaHei", 10))
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
