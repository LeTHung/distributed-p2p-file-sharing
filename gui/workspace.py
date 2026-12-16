"""Interactive LAN workspace. All network and filesystem operations run off the Qt thread."""
import logging
import os
import re
from pathlib import Path
import socket
import sys
import threading
import time
from ipaddress import IPv4Address

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMainWindow, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from common.metadata import read_torrent, torrent_bytes
from gui.process_manager import ROOT, Manager
from peer.node import Node
from peer.uploader import tracker_request


def button(title, action):
    b = QPushButton(title)
    b.clicked.connect(action)
    return b


def spin(value, high=65535):
    box = QSpinBox()
    box.setRange(0, high)
    box.setValue(value)
    return box


def row(layout, *items):
    line = QHBoxLayout()
    for item in items:
        line.addWidget(QLabel(item) if isinstance(item, str) else item)
    layout.addLayout(line)


def table(*headers):
    grid = QTableWidget(0, len(headers))
    grid.setHorizontalHeaderLabels(headers)
    grid.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    grid.setEditTriggers(QTableWidget.NoEditTriggers)
    grid.verticalHeader().hide()
    grid.setShowGrid(False)
    grid.setAlternatingRowColors(True)
    return grid


def fill(grid, rows):
    grid.setRowCount(len(rows))
    for i, values in enumerate(rows):
        for j, value in enumerate(values):
            if isinstance(value, QProgressBar):
                grid.setCellWidget(i, j, value)
            else:
                item = QTableWidgetItem(str(value))
                item.setToolTip(item.text())
                grid.setItem(i, j, item)


def bar(n, total, label):
    meter = QProgressBar()
    meter.setRange(0, max(1, total))
    meter.setValue(n)
    meter.setFormat(label)
    return meter


class Topology(QWidget):
    nodes = ()
    endpoint = ""

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        center = self.width() // 2
        count = min(len(self.nodes), 6)
        for i, node in enumerate(self.nodes[:count]):
            x = (2*i+1)*self.width()//(2*count)
            p.setPen(QPen(QColor("#72afd3"), 2))
            p.drawLine(center, 49, x, 98)
            p.setBrush(QColor("#00816f"))
            p.drawEllipse(x-7, 91, 14, 14)
            p.setPen(QColor("#193558"))
            width = self.width()//count
            p.drawText(x-width//2, 108, width, 30, Qt.AlignCenter,
                       p.fontMetrics().elidedText(node["peer_id"], Qt.ElideRight, width-8))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#163457"))
        p.drawRoundedRect(center-145, 6, 290, 44, 12, 12)
        p.setPen(QColor("white"))
        p.drawText(center-145, 6, 290, 44, Qt.AlignCenter, self.endpoint or "Chưa kết nối")


class Events(logging.Handler):
    def __init__(self, send):
        super().__init__()
        self.send = send

    def emit(self, record):
        message = record.getMessage()
        if any(key in message for key in ("TFT grant", "[FAILOVER]", "OK ←", "Sent chunk=")):
            self.send(message)


class Workspace(QMainWindow):
    result = Signal(object)
    message = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("P2P Studio   /   Nhóm 6")
        self.resize(1180, 790)
        self.node = self.address = None
        self.busy = self.pending = self.closing = False
        self.retrying = set()
        self.generation = self.failures = self.grants = 0
        self.manager = Manager()
        self.manager.line.connect(self.tracker_line)
        self.manager.ended.connect(self.ended)
        self.result.connect(self.finish)
        self.message.connect(self.event_log)
        self.events = Events(self.message.emit)
        logging.getLogger().addHandler(self.events)
        logging.getLogger().setLevel(logging.INFO)
        self.setStyleSheet("""
          QWidget{background:#f1f5fa;color:#183456;font:10pt 'Segoe UI'}
          QLineEdit,QComboBox,QSpinBox,QPlainTextEdit,QTableWidget{background:white;border:1px solid #d0ddeb;border-radius:6px;padding:6px;alternate-background-color:#f6f9fc}
          QPushButton{background:#215cc4;color:white;border:0;border-radius:6px;padding:9px 14px;font-weight:600}
          QPushButton:hover{background:#15499d} QPushButton:disabled{background:#9babbe}
          QHeaderView::section,QTabBar::tab{background:#e4ecf7;padding:9px;border:0}
          QTabBar::tab:selected{background:white;color:#1954b0;border-bottom:3px solid #1954b0}
          QProgressBar{background:#edf3fa;text-align:center;border:0;color:#112c46}
          QProgressBar::chunk{background:#73dec3}
        """)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 16, 24, 18)
        layout.setSpacing(12)
        brand = QLabel("P2P Studio   /   LAN")
        brand.setStyleSheet("font: bold 18pt 'Segoe UI'")
        self.mode = QComboBox()
        self.mode.addItems(["Peer", "Tracker"])
        row(layout, brand, "Không gian", self.mode, button("Demo một máy", self.demo))
        self.local = QComboBox()
        self.local.setEditable(True)
        try:
            ips = socket.gethostbyname_ex(socket.gethostname())[2]
        except OSError:
            ips = []
        self.local.addItems(sorted(set(ips), key=lambda s: not s.startswith("192.168.")))
        self.local.addItem("127.0.0.1")
        self.remote = QLineEdit()
        self.remote.setPlaceholderText("IP máy Huỳnh")
        self.port = spin(9000)
        self.port.setMinimum(1)
        self.start = button("Kết nối", self.toggle)
        self.temp = QCheckBox("PostgreSQL 18 tạm")
        self.temp.setChecked(True)
        self.remote_label = QLabel("IP Tracker")
        row(layout, "IP máy này", self.local, self.remote_label, self.remote, self.temp,
            "Cổng Tracker", self.port, self.start)
        self.identity = QWidget()
        settings = QVBoxLayout(self.identity)
        settings.setContentsMargins(0,0,0,0)
        self.name = QLineEdit(socket.gethostname())
        self.listen = spin(7001)
        self.listen.setMinimum(1)
        self.rate = spin(512, 65536)
        self.workers = spin(4, 32)
        self.workers.setMinimum(1)
        row(settings, "Tên peer", self.name, "Cổng peer", self.listen, "Gửi KiB/s", self.rate,
            "Worker", self.workers)
        layout.addWidget(self.identity)
        self.note = QLabel("Chọn IP, nhập IP Tracker và kết nối để trao đổi tệp.")
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        self.note.setStyleSheet("background:#dcebf9;border-radius:8px;padding:10px")
        layout.addWidget(self.note)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        files = QWidget()
        self.tabs.addTab(files, "Trao đổi tệp")
        v = QVBoxLayout(files)
        self.catalog = QComboBox()
        self.catalog.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.catalog.setMinimumWidth(280)
        row(v, self.catalog, button("Làm mới", self.poll), button("Tải và seed", self.get_file),
            button("Nhập .torrent", self.import_file))
        row(v, button("Chia sẻ nhiều tệp", self.share_files), button("Xuất .torrent", self.export_file),
            button("Mở thư mục tải", self.folder))
        self.files = table("Tệp", "Chunk xác minh", "Trạng thái")
        v.addWidget(self.files)
        self.files_page = files
        network = QWidget()
        self.tabs.addTab(network, "Mạng && heartbeat")
        v = QVBoxLayout(network)
        self.map = Topology()
        self.map.setFixedHeight(145)
        v.addWidget(self.map)
        self.summary = QLabel()
        v.addWidget(self.summary)
        self.peers = table("Peer ID", "Địa chỉ", "Tệp", "Chunk", "Tuổi heartbeat / TTL")
        v.addWidget(self.peers)
        self.activity = QWidget()
        self.tabs.addTab(self.activity, "Tit-for-Tat && failover")
        v = QVBoxLayout(self.activity)
        self.stats = QLabel()
        v.addWidget(self.stats)
        self.scores = table("Nguồn", "Điểm nhận so với cao nhất")
        v.addWidget(self.scores)
        self.failover = QLabel("Chưa có sự cố nguồn")
        self.failover.setTextFormat(Qt.PlainText)
        self.failover.setWordWrap(True)
        self.failover.setStyleSheet("padding:8px;background:#fff0cb;color:#724806;border-radius:6px")
        v.addWidget(self.failover)
        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        self.history.setMaximumBlockCount(300)
        v.addWidget(self.history)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(1000)
        self.tabs.addTab(self.logs, "Nhật ký")
        self.mode.currentIndexChanged.connect(self.configure)
        self.configure()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(2000)

    def demo(self):
        from gui.main import Studio
        if not hasattr(self, "legacy"):
            self.legacy = Studio()
        self.legacy.show()
        self.legacy.raise_()

    def configure(self):
        tracker = bool(self.mode.currentIndex())
        active = self.address is not None
        for widget in (self.identity, self.remote, self.remote_label):
            widget.setVisible(not tracker)
        self.temp.setVisible(tracker)
        for widget in (self.mode, self.local, self.remote, self.port, self.identity, self.temp):
            widget.setEnabled(not active and not self.busy)
        self.tabs.setTabVisible(0, not tracker)
        self.tabs.setTabVisible(2, not tracker)
        self.files_page.setEnabled(self.node is not None and not self.busy)
        self.start.setEnabled(not self.busy)
        self.start.setText("Dừng" if active else "Bật Tracker" if tracker else "Kết nối")
        if not active:
            self.tabs.setCurrentIndex(int(tracker))
            self.note.setText("Chọn IP máy này rồi bật Tracker." if tracker else
                              "Nhập tên và IP Tracker. Mỗi peer dùng một cổng trên máy mình.")

    def dispatch(self, work, callback, failure=None):
        generation = self.generation
        def task():
            try:
                value = work()
            except Exception as exc:
                self.result.emit((generation, failure or self.error, str(exc)[:240]))
            else:
                self.result.emit((generation, callback, value))
        threading.Thread(target=task, daemon=True).start()

    def finish(self, result):
        generation, callback, value = result
        if generation == self.generation:
            callback(value)

    def error(self, message):
        self.note.setText(message)
        self.logs.appendPlainText(message)

    def toggle(self):
        if self.address:
            self.generation += 1
            self.busy = True
            self.configure()
            if self.node:
                self.dispatch(self.node.close, self.reset, self.reset)
            else:
                self.manager.stop(0)
            return
        try:
            local = str(IPv4Address(self.local.currentText().strip()))
            tracker = self.mode.currentIndex()
            host = local if tracker else str(IPv4Address(self.remote.text().strip()))
            if any(IPv4Address(s).is_unspecified or IPv4Address(s).is_multicast for s in (host, local)):
                raise ValueError()
            with socket.socket() as probe:
                probe.bind((local, 0))
        except (ValueError, OSError):
            self.error("Kiểm tra IPv4 máy này và IPv4 Tracker.")
            return
        self.address = (host, self.port.value())
        self.busy = True
        self.configure()
        self.note.setText("Đang kết nối…")
        if tracker:
            self.manager.start(0, ["tracker"], {"TRACKER_HOST": host, "TRACKER_PORT": str(self.port.value())},
                               self.temp.isChecked())
        else:
            args = (self.address, local, self.listen.value(), self.name.text(), ROOT/"downloads",
                    self.rate.value()*1024, self.workers.value())
            self.dispatch(lambda: Node(*args), self.connected, self.reset)

    def connected(self, node):
        self.node = node
        self.busy = False
        self.configure()
        self.note.setText("Trực tuyến   •   " + (node.peer_id if node else "Tracker")
                          + "   /   " + "%s:%s" % self.address)
        self.poll()
        if self.closing:
            self.toggle()

    def tracker_line(self, index, line):
        self.logs.appendPlainText(line)
        if "Tracker listening at" in line:
            self.connected(None)

    def ended(self, index, code):
        self.manager.jobs.pop(index, None)
        self.manager.cancelled.discard(index)
        self.reset("Tracker đã dừng. Xem Nhật ký." if code else None)

    def reset(self, error=None):
        self.generation += 1
        self.node = self.address = None
        self.pending = self.busy = False
        self.catalog.clear()
        self.map.nodes = ()
        self.map.endpoint = ""
        self.map.update()
        self.summary.clear()
        self.stats.clear()
        self.history.clear()
        self.failover.setText("Chưa có sự cố nguồn")
        self.retrying = set()
        self.failures = self.grants = 0
        for grid in (self.files, self.peers, self.scores):
            grid.setRowCount(0)
        self.configure()
        if error:
            self.error(error)
        if self.closing:
            self.close()

    def closeEvent(self, event):
        if self.address:
            self.closing = True
            if not self.busy:
                self.toggle()
            event.ignore()
        else:
            logging.getLogger().removeHandler(self.events)
            event.accept()

    def poll(self):
        if not self.address or self.pending or self.busy:
            return
        self.pending = True
        addr = self.address
        def fetch():
            status = tracker_request(addr, {"type": "network_status"}, 4)
            return status, tracker_request(addr, {"type": "list_files"}, 4)["files"]
        self.dispatch(fetch, self.render, self.offline)

    def offline(self, error):
        self.pending = False
        self.map.endpoint = "Mất kết nối Tracker"
        self.map.nodes = ()
        self.map.update()
        self.peers.setRowCount(0)
        self.catalog.clear()
        self.summary.setText("Chưa có dữ liệu mới. Đang thử lại…")
        self.logs.appendPlainText(error)

    def render(self, data):
        self.pending = False
        status, files = data
        nodes = status["nodes"]
        ttl = status["ttl"]
        self.map.nodes = nodes
        self.map.endpoint = "Tracker   %s:%s" % self.address
        self.map.update()
        self.summary.setText(f"{len(nodes)} peer   •   {len(files)} tệp   •   {time.strftime('%H:%M:%S')}   ·   "
                             "Sơ đồ đăng ký (tối đa 6). Bảng liệt kê mọi peer còn hạn.")
        fill(self.peers, [(n["peer_id"], f'{n["host"]}:{n["port"]}', n["files"], n["chunks"],
                           bar(n["age"], ttl, f'{n["age"]} / {ttl} s')) for n in nodes])
        if not self.node:
            return
        if not self.catalog.view().isVisible():
            selected = self.catalog.currentData()
            self.catalog.clear()
            for f in files:
                self.catalog.addItem(f'{f["file_name"]}   ·   {f["total_chunks"]} chunk   ·   {f["file_id"][:8]}', f)
                if selected and f["file_id"] == selected["file_id"]:
                    self.catalog.setCurrentIndex(self.catalog.count()-1)
        node = self.node
        rows = []
        for task in self.node.tasks.copy().values():
            n = len(task.available())
            total = task.metadata["total_chunks"]
            rows.append((task.metadata["file_name"], bar(n, total, f"{n} / {total}"),
                         task.status))
        fill(self.files, rows)
        scores = node.server.upload_policy.scores()
        highest = max(scores.values(), default=1)
        fill(self.scores, [(k, bar(v//1024, highest//1024, f"{v/1024:.1f} KiB"))
                           for k,v in sorted(scores.items(), key=lambda item: -item[1])])
        sent = node.server.metrics.snapshot()["successful_chunks"]
        self.stats.setText(f"Đã gửi {sent} chunk     •     {self.grants} lượt ưu tiên khi tranh chấp"
                           f"     •     {self.failures} lần thử chuyển nguồn")

    def event_log(self, line):
        if not self.node:
            return
        chunk = re.search(r"chunk (\d+)", line, re.I)
        if chunk and "[FAILOVER]" in line:
            self.retrying.add(chunk[1])
            self.failover.setText("Đang tìm nguồn khác   •   " + line[:160])
        elif chunk and chunk[1] in self.retrying and "OK ←" in line:
            self.retrying.discard(chunk[1])
            self.failover.setText("Đã nhận lại chunk   •   " + line[:160])
        self.failures += int("[FAILOVER]" in line)
        self.grants += int("TFT grant" in line)
        self.logs.appendPlainText(line)
        if "Sent chunk=" not in line:
            self.history.appendPlainText(time.strftime("%H:%M:%S  ") + line)

    def share_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Chọn tệp chia sẻ")
        node = self.node
        for path in paths:
            self.dispatch(lambda p=path: node.share(p), self.shared)

    def shared(self, task):
        self.note.setText("Đang chia sẻ   •   " + task.metadata["file_name"])
        self.poll()

    def get_file(self):
        item = self.catalog.currentData()
        if item:
            self.receive((item, None))
        else:
            self.error("Chưa có tệp. Chờ nguồn đăng ký rồi làm mới.")

    def receive(self, selection):
        item, pieces = selection
        node = self.node
        self.note.setText("Đang yêu cầu   •   " + item["file_name"])
        self.dispatch(lambda: node.download(item["file_id"], pieces),
                      lambda p: self.note.setText("Đã xác minh và chia sẻ   •   " + str(p)))

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Nhập metadata", "", "Torrent (*.torrent)")
        if path:
            node = self.node
            self.dispatch(lambda: read_torrent(Path(path), node.rpc("list_files")["files"]), self.receive)

    def export_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn tệp nguồn")
        if path:
            dest, _ = QFileDialog.getSaveFileName(self, "Xuất metadata", path+".torrent", "Torrent (*.torrent)")
            if dest and Path(dest).resolve() != Path(path).resolve():
                self.dispatch(lambda: Path(dest).write_bytes(torrent_bytes(Path(path), 131072)),
                              lambda _: self.note.setText("Đã xuất " + dest))

    def folder(self):
        self.node.folder.mkdir(parents=True, exist_ok=True)
        os.startfile(self.node.folder)


def run():
    if "--demo" in sys.argv:
        from gui.main import run as demo
        return demo()
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    window = Workspace()
    window.show()
    sys.exit(app.exec())
