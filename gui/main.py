import hashlib
import os
from pathlib import Path
import re
import sys
import threading
import time
from collections import deque
from uuid import uuid4

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPlainTextEdit, QPushButton,
    QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)
from common.metadata import build_metadata, torrent_bytes
from gui.process_manager import Manager, NAMES, ROOT
from gui.visuals import Plot

PAGES = ["Tổng quan", "Tệp chia sẻ", "Quản lý peer", "Truyền dữ liệu", "Tit-for-Tat", "Nhật ký"]
IDS = [name.replace(" ", "-") for name in NAMES]
CHUNK = 131072


def label(text, role=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(role)
    widget.setWordWrap(True)
    return widget


def button(text, callback, role=""):
    widget = QPushButton(text)
    widget.setObjectName(role)
    widget.clicked.connect(lambda: callback())
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def card(layout, title, stretch=0):
    box = QFrame()
    box.setObjectName("card")
    layout.addWidget(box, stretch)
    inner = QVBoxLayout(box)
    inner.setContentsMargins(18, 14, 18, 14)
    inner.setSpacing(8)
    inner.addWidget(label(title, "heading"))
    return inner


class Studio(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("P2P Studio  ·  Nhóm 6")
        self.resize(1220, 810)
        self.manager = Manager()
        self.manager.line.connect(self.event_line)
        self.manager.ended.connect(self.ended)
        self.manager.prepared.connect(self.prepared)
        self.manager.failed.connect(self.fail)
        self.live, self.lost = set(), set()
        self.states = ["Đã tắt"] * 5
        self.edges, self.beats, self.credits = {}, {}, {}
        self.parts = {3: {}, 4: {}}
        self.done = set()
        self.history = deque([(0, 0)] * 60, maxlen=60)
        self.rx, self.tx = [0]*5, [0]*5
        self.lines = deque(maxlen=1500)
        self.source = None
        self.total = 0
        self.stage = ""
        self.busy = self.closing = self.stopping = False
        self.last_tick = time.monotonic()
        self.dark = False
        self.build()
        self.theme()
        self.show_page(0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(80)

    def build(self):
        container = QWidget()
        self.setCentralWidget(container)
        outer = QHBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(200)
        outer.addWidget(rail)
        side = QVBoxLayout(rail)
        side.setContentsMargins(14, 26, 14, 20)
        side.addWidget(label("  P2P  Studio", "brand"))
        side.addSpacing(28)
        self.nav = []
        for i, title in enumerate(PAGES):
            b = button(["◉", "▤", "◫", "⇄", "◎", "≡"][i]+"    "+title,
                       lambda i=i: self.show_page(i), "nav")
            b.setCheckable(True)
            self.nav.append(b)
            side.addWidget(b)
        side.addStretch()
        side.addWidget(button("◐    Đổi giao diện", self.toggle_theme, "nav"))
        side.addWidget(label("  BITTORRENT LITE   /   06", "sub"))
        content = QVBoxLayout()
        outer.addLayout(content, 1)
        content.setContentsMargins(24, 18, 24, 16)
        content.setSpacing(12)
        header = QHBoxLayout()
        content.addLayout(header)
        self.title = label("", "title")
        header.addWidget(self.title, 1)
        header.addWidget(button("Dừng tất cả", self.stop_all))
        self.demo_btn = button("▶   Chạy demo", self.demo, "primary")
        header.addWidget(self.demo_btn)
        self.banner = label("Chạy demo tự động hoặc chọn tệp và bật từng peer trong Quản lý peer.", "banner")
        content.addWidget(self.banner)
        self.pages = QStackedWidget()
        content.addWidget(self.pages, 1)
        overview, files, peers, transfers, tft, logs = [self.page() for _ in PAGES]
        metrics = QHBoxLayout()
        overview.addLayout(metrics)
        self.metrics = []
        for name in ("Peer trực tuyến", "Nhận đã xác minh", "Gửi hoàn tất", "Chunk C + D"):
            panel = card(metrics, name, 1)
            value = label("0", "number")
            self.metrics.append(value)
            panel.addWidget(value)
        graphs = QHBoxLayout()
        overview.addLayout(graphs, 4)
        panel = card(graphs, "Sơ đồ mạng", 5)
        self.graph = Plot(self, "network")
        panel.addWidget(self.graph, 1)
        panel.addWidget(label("Nét đứt  ·  Tracker và heartbeat      Nét liền  ·  Chunk đã nhận", "muted"))
        panel = card(graphs, "Tốc độ toàn mạng", 3)
        self.speed = Plot(self, "speed")
        panel.addWidget(self.speed, 1)
        legend = QLabel('<b style="color:#367cf6">● Nhận</b>　<b style="color:#00ad94">● Gửi</b>')
        panel.addWidget(legend)
        recent = card(overview, "Sự kiện gần nhất", 1)
        self.recent = QPlainTextEdit()
        self.recent.setReadOnly(True)
        self.recent.setMaximumBlockCount(5)
        self.recent.setMaximumHeight(104)
        recent.addWidget(self.recent)
        panel = card(files, "Nguồn dữ liệu")
        self.file_info = label("Chưa chọn tệp")
        self.file_info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        panel.addWidget(self.file_info)
        actions = QHBoxLayout()
        panel.addLayout(actions)
        for text, fn in [("Chọn tệp", self.choose), ("Tạo mẫu 8 MiB", self.sample),
                         ("Xuất .torrent", self.export), ("Mở kết quả", self.open_folder)]:
            actions.addWidget(button(text, fn))
        panel.addWidget(label("Mỗi chunk dài tối đa 128 KiB. Tệp .torrent v1 dùng SHA-1 cho piece. Mạng nội bộ xác minh bằng SHA-256.", "muted"))
        panel.addWidget(button("Cấu hình và bật peer  →", lambda: self.show_page(2), "primary"))
        files.addStretch()
        panel = card(peers, "Tiến trình trên máy này")
        self.temp = QCheckBox("PostgreSQL 18 tạm cho demo (bỏ chọn để dùng .env)")
        self.temp.setChecked(True)
        panel.addWidget(self.temp)
        grid = QGridLayout()
        grid.setVerticalSpacing(15)
        panel.addLayout(grid)
        for c, name in enumerate(["Tiến trình", "Cổng", "Gửi KiB/s", "Worker", "Trạng thái", "Điều khiển"]):
            grid.addWidget(label(name, "muted"), 0, c)
        self.rows = []
        for i, name in enumerate(NAMES):
            port, rate, workers = QSpinBox(), QSpinBox(), QSpinBox()
            for field, low, high, value in [(port, 1, 65535, 7000+i if i else 9000),
                                             (rate, 0, 65536, 512), (workers, 1, 32, 2)]:
                field.setRange(low, high)
                field.setValue(value)
            status = label("Đã tắt")
            action = button("Bật" if i < 3 else "Tải và seed", lambda i=i: self.toggle(i))
            self.rows.append((port, rate, workers, status, action))
            for c, item in enumerate([label(name), port, rate, workers, status, action]):
                grid.addWidget(item if i or c not in (2, 3) else label("—"), i+1, c)
        panel.addWidget(label("Rate 0 cho phép gửi không giới hạn. Worker của Peer C và D điều khiển tải song song.", "muted"))
        panel.addWidget(button("Mô phỏng mất kết nối Seeder A", lambda: self.crash(), "danger"))
        peers.addStretch()
        self.maps = {}
        for i in (3, 4):
            panel = card(transfers, NAMES[i], 1)
            summary = label("Chờ tải")
            panel.addWidget(summary)
            plot = Plot(self, "chunks")
            plot.node = i
            panel.addWidget(plot, 1)
            panel.addWidget(QLabel('<font color="#367cf6">■ Seeder A</font>　<font color="#00ad94">■ Seeder B</font>　<font color="#ec9448">■ Peer C</font>　<font color="#ac63ce">■ Peer D</font>　■ Đã có'))
            self.maps[i] = (summary, plot)
        transfers.addWidget(button("Mở thư mục kết quả", self.open_folder))
        panel = card(tft, "Đóng góp đã xác minh")
        panel.addWidget(label("Điểm được tính riêng tại mỗi peer từ số byte nhận đúng hash trong hai cửa sổ 30 giây. Khi có tranh chấp, ba lượt ưu tiên điểm cao và lượt thứ tư dành cho peer chờ lâu nhất.", "muted"))
        self.ranks = label("Đang chờ dữ liệu")
        panel.addWidget(self.ranks)
        self.grants = QPlainTextEdit()
        self.grants.setReadOnly(True)
        self.grants.setMaximumBlockCount(250)
        card(tft, "Quyết định cấp lượt khi có cạnh tranh", 1).addWidget(self.grants)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Lọc theo peer, heartbeat, FAILOVER, TFT, chunk…")
        self.filter.textChanged.connect(self.filter_logs)
        logs.addWidget(self.filter)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(1500)
        logs.addWidget(self.logs, 1)
        logs.addWidget(button("Lưu nhật ký đang hiển thị", self.save_logs))

    def page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        self.pages.addWidget(page)
        return layout

    def show_page(self, index):
        self.pages.setCurrentIndex(index)
        self.title.setText(PAGES[index])
        for i, item in enumerate(self.nav):
            item.setChecked(i == index)

    def toggle_theme(self):
        self.dark = not self.dark
        self.theme()

    def theme(self):
        bg, self.panel, self.ink, self.muted, self.border = (
            ("#101827", "#19273b", "#eff5ff", "#acc0dc", "#34445e") if self.dark else
            ("#f2f5fa", "#ffffff", "#142742", "#586e89", "#dce5ef"))
        self.setStyleSheet(f"""
        QMainWindow {{background:{bg}}}
        QWidget {{color:{self.ink}; font: 10pt 'Segoe UI'}}
        QFrame#rail {{background:#10203b}}
        QLabel#brand {{color:white;font:bold 17pt 'Segoe UI'}}
        QLabel#sub {{color:#9ab0d1;font:9pt 'Segoe UI'}}
        QLabel#title {{font:bold 20pt 'Segoe UI'}}
        QLabel#number {{font:bold 17pt 'Segoe UI'}}
        QLabel#heading {{font:bold 11pt 'Segoe UI'}}
        QLabel#muted {{color:{self.muted}}}
        QLabel#banner {{background:{self.panel};padding:10px;border-left:4px solid #3778ea;border-radius:4px}}
        QFrame#card {{background:{self.panel};border:1px solid {self.border};border-radius:14px}}
        QPushButton,QSpinBox,QLineEdit {{background:{self.panel};border:1px solid {self.border};border-radius:8px;padding:8px}}
        QPushButton:hover {{border:1px solid #4286ec}}
        QPushButton#primary,QPushButton#nav:checked {{background:#2866d6;color:white;border:none}}
        QPushButton#danger {{color:#e25656}}
        QPushButton#nav {{background:transparent;color:#cfdbf1;text-align:left;padding:12px;border:none}}
        QPushButton#nav:hover {{background:#244063}}
        QPushButton:disabled {{color:#91a4bd}}
        QPlainTextEdit {{background:{self.panel};border:none;border-radius:8px;font:10pt Consolas;padding:4px}}
        """)

