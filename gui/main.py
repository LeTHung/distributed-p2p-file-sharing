import hashlib
import socket
from ipaddress import IPv4Address
import json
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
from peer.uploader import tracker_request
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
        self.setWindowTitle("P2P Studio  ·  Demo một máy")
        self.resize(1220, 810)
        self.manager = Manager()
        self.manager.line.connect(self.event_line)
        self.manager.ended.connect(self.ended)
        self.manager.prepared.connect(self.prepared)
        self.manager.failed.connect(self.fail)
        self.manager.catalog.connect(self.show_catalog)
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
        self.role = QComboBox()
        self.role.addItems(["Demo một máy", "LAN · Tracker", "LAN · Seeder A", "LAN · Seeder B",
                            "LAN · Peer C", "LAN · Peer D"])
        header.addWidget(self.role)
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
        self.network_box = QFrame()
        self.network_box.setObjectName("card")
        peers.addWidget(self.network_box)
        fields = QGridLayout(self.network_box)
        self.local_ip = QComboBox()
        self.local_ip.setEditable(True)
        try:
            addresses = socket.gethostbyname_ex(socket.gethostname())[2]
        except OSError:
            addresses = []
        self.local_ip.addItems(sorted((ip for ip in addresses if not ip.startswith(("127.", "169.254."))),
                                      key=lambda ip: not ip.startswith("192.168.")))
        self.tracker_ip = QLineEdit()
        self.tracker_ip.setPlaceholderText("IP máy chạy Tracker")
        fields.addWidget(label("IP máy này"), 0, 0)
        fields.addWidget(self.local_ip, 0, 1)
        fields.addWidget(label("IP Tracker"), 0, 2)
        fields.addWidget(self.tracker_ip, 0, 3)
        self.refresh = button("Lấy danh sách tệp", self.fetch_catalog)
        self.catalog = QComboBox()
        self.catalog.setMinimumWidth(180)
        self.catalog.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        fields.addWidget(self.refresh, 1, 0)
        fields.addWidget(self.catalog, 1, 1, 1, 3)
        self.network_box.hide()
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
        self.crash_btn = button("Mô phỏng mất kết nối Seeder A", self.crash, "danger")
        panel.addWidget(self.crash_btn)
        self.role.currentIndexChanged.connect(self.change_role)
        self.tracker_ip.textChanged.connect(self.catalog.clear)
        self.rows[0][0].valueChanged.connect(self.catalog.clear)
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
        self.bandwidth = label("Đang chờ dữ liệu", "muted")
        panel.addWidget(self.bandwidth)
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


    def note(self, message):
        self.banner.setText(message)
        self.record("Studio", message)

    def fail(self, message):
        self.busy = False
        if self.stage and self.source:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / "failed.log").write_text("\n".join(self.lines) + "\n" + message, encoding="utf8")
            except OSError:
                pass
        self.stage = ""
        self.note("Cần kiểm tra • " + message)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn tệp để chia sẻ")
        if path:
            self.prepare(Path(path))

    def sample(self):
        self.prepare(None)

    def prepare(self, path):
        if self.role.currentIndex() in (1, 4, 5):
            return self.note("Máy nhận chọn tệp từ Tracker trong Quản lý peer. Chọn vai trò Seeder để mở tệp nguồn.")
        if self.busy or any(self.manager.jobs) or self.stage not in ("", "file"):
            self.note("Dừng các peer trước khi đổi tệp.")
            return
        self.busy = True
        self.note("Đang tạo metadata và tính SHA-256…")
        demo = bool(self.stage)

        def work():
            try:
                source = path
                if source is None:
                    source = ROOT / "data" / f"demo-{uuid4().hex[:8]}.bin"
                    source.parent.mkdir(exist_ok=True)
                    source.write_bytes(os.urandom((2 if demo else 8)*1024*1024))
                meta = build_metadata(source, CHUNK)
                if not meta["total_chunks"]:
                    raise ValueError("Tệp trống")
                self.manager.prepared.emit((source, meta))
            except (OSError, ValueError) as error:
                self.manager.failed.emit(str(error))
        threading.Thread(target=work, daemon=True).start()

    def prepared(self, result):
        self.busy = False
        self.source, self.meta = result
        self.folder = ROOT / "downloads" / uuid4().hex[:10]
        self.total = self.meta["total_chunks"]
        self.parts = {3: {}, 4: {}}
        self.credits.clear()
        self.grants.clear()
        self.done.clear()
        self.edges.clear()
        self.lost.clear()
        self.file_info.setText(f"{self.source.name}\n{self.meta['file_size']:,} byte   •   {self.total} chunk\n"
                               f"SHA-256   {self.meta['file_id']}")
        self.note(f"{self.source.name}   •   {self.total} chunk   •   Đã tạo metadata")
        if self.stage == "file":
            self.stage = "tracker"
            self.start(0)

    def export(self):
        if not self.source or self.busy or self.stage:
            return self.note("Hãy chọn một tệp trước.")
        name, _ = QFileDialog.getSaveFileName(self, "Xuất metadata", self.source.name+".torrent",
                                               "BitTorrent v1 (*.torrent)")
        if name:
            try:
                data = torrent_bytes(self.source, CHUNK)
                with open(name, "xb") as output:
                    output.write(data)
                self.note("Đã xuất " + name)
            except (OSError, ValueError) as error:
                self.note(str(error))

    def open_folder(self):
        if not self.total:
            return self.note("Hãy chọn một tệp trước.")
        self.folder.mkdir(parents=True, exist_ok=True)
        os.startfile(self.folder)

    def save_logs(self):
        name, _ = QFileDialog.getSaveFileName(self, "Lưu nhật ký", "p2p.log", "Log (*.log)")
        if name:
            try:
                Path(name).write_text(self.logs.toPlainText(), encoding="utf8")
            except OSError as error:
                self.note(str(error))

    def record(self, name, line):
        entry = f"{time.strftime('%H:%M:%S')}  {name:9}  {line}"
        self.lines.append(entry)
        if self.filter.text().casefold() in entry.casefold():
            self.logs.appendPlainText(entry)

    def filter_logs(self, query):
        self.logs.setPlainText("\n".join(x for x in self.lines if query.casefold() in x.casefold()))

    def change_role(self, role):
        self.show_page(2)
        self.network_box.setVisible(bool(role))
        self.tracker_ip.setEnabled(role > 1)
        self.refresh.setVisible(role >= 4)
        self.catalog.setVisible(role >= 4)
        self.catalog.clear()
        self.crash_btn.setVisible(role in (0, 2))
        self.temp.setVisible(role < 2)
        self.demo_btn.setVisible(not role)
        self.live.clear()
        self.lost.clear()
        self.states = ["Máy khác" if role and j+1 != role else "Đã tắt" for j in range(5)]
        self.parts = {3: {}, 4: {}}
        self.done.clear()
        self.credits.clear()
        self.beats.clear()
        self.edges.clear()
        self.source = None
        self.total = 0
        self.file_info.setText("Chưa chọn tệp")
        self.note(["Chọn tệp hoặc chạy demo tự động.",
                   "Chọn IP mạng LAN của máy này, bật Tracker và gửi IP cùng cổng cho nhóm.",
                   "Nhập IP Tracker, chọn tệp trong Tệp chia sẻ rồi bật Seeder A.",
                   "Nhập IP Tracker, chọn cùng tệp với A rồi bật Seeder B.",
                   "Nhập IP Tracker, lấy danh sách tệp rồi chọn Tải và seed.",
                   "Nhập IP Tracker, lấy danh sách tệp rồi chọn Tải và seed."][role])
        self.tick()

    def addresses(self):
        local = IPv4Address(self.local_ip.currentText().strip())
        tracker = local if self.role.currentIndex() == 1 else IPv4Address(self.tracker_ip.text().strip())
        if any(ip.is_unspecified or ip.is_multicast or ip.is_loopback for ip in (local, tracker)):
            raise ValueError("Chọn địa chỉ IPv4 LAN của từng máy.")
        with socket.socket() as probe:
            probe.bind((str(local), 0))
        return str(local), str(tracker)

    def fetch_catalog(self):
        try:
            _, host = self.addresses()
        except (ValueError, OSError) as error:
            return self.fail(str(error))
        endpoint = host, self.rows[0][0].value()
        self.catalog.clear()
        self.busy = True
        self.note("Đang hỏi Tracker…")
        def fetch():
            try:
                result = tracker_request(endpoint, {"type": "list_files"}, 5)
                self.manager.catalog.emit(result["files"])
            except Exception as error:
                self.manager.failed.emit(f"Không lấy được danh sách từ {host} ({type(error).__name__})")
        threading.Thread(target=fetch, daemon=True).start()

    def show_catalog(self, items):
        self.busy = False
        for item in items:
            self.catalog.addItem(f"{item['file_name']}  •  {item['total_chunks']} chunk  •  {item['file_id'][:10]}", item)
        self.states[0] = "Đã phản hồi"
        self.note(f"Tracker trả về {len(items)} tệp có nguồn đang hoạt động.")

    def toggle(self, i):
        if self.stage or self.stopping:
            return self.note("Dừng demo trước khi điều khiển thủ công.")
        if i in self.manager.jobs:
            if i == 0:
                return self.stop_all()
            self.manager.stop(i)
        else:
            self.start(i)

    def start(self, i):
        if self.busy or i in self.manager.jobs:
            return
        role = self.role.currentIndex()
        local = tracker = "127.0.0.1"
        if role:
            if role != i+1:
                return self.fail("Chọn đúng vai trò trên máy này.")
            try:
                local, tracker = self.addresses()
            except (ValueError, OSError) as error:
                return self.fail(str(error))
            if 0 < i < 3 and not self.source:
                return self.fail("Chọn tệp để chia sẻ trước.")
            if i >= 3:
                item = self.catalog.currentData()
                if not item:
                    return self.fail("Lấy danh sách và chọn tệp từ Tracker trước.")
                if not self.total or self.meta["file_id"] != item["file_id"]:
                    self.folder = ROOT / "downloads" / uuid4().hex[:10]
                self.meta = item
                self.total = item["total_chunks"]
                self.file_info.setText(f"{item['file_name']}\nSHA-256  {item['file_id']}")
        if not role and i and (0 not in self.live or not self.source):
            return self.fail("Chọn tệp và chờ Tracker sẵn sàng.")
        if not role and i >= 3 and not (self.live - {0, i}):
            return self.fail("Bật ít nhất một nguồn trước khi tải.")
        port, rate, workers, _, _ = self.rows[i]
        env = {"TRACKER_HOST": tracker, "TRACKER_PORT": str(self.rows[0][0].value())}
        if self.stage:
            env.update(HEARTBEAT_INTERVAL_SECONDS="1", PEER_TTL_SECONDS="5",
                       TRACKER_CLEANUP_INTERVAL_SECONDS="1")
        args = ["tracker"]
        if i:
            if i <= 2:
                args = ["seed", str(self.source), "--port", str(port.value()), "--chunk-size", str(CHUNK)]
            else:
                self.parts[i].clear()
                self.done.discard(i)
                args = ["peer", self.meta["file_id"], "--serve-port", str(port.value()),
                        "--output-dir", str(self.folder / NAMES[i])]
            if role:
                args += ["--host" if i <= 2 else "--serve-host", local, "--advertise-host", local]
            args += ["--peer-id", IDS[i], "--upload-rate", str(rate.value()*1024),
                     "--workers", str(workers.value())]
        self.states[i] = "Đang bật"
        self.lost.discard(i)
        self.manager.start(i, args, env, i == 0 and self.temp.isChecked())
        self.note("Đang khởi động " + NAMES[i] + (" và PostgreSQL tạm…" if not i and self.temp.isChecked() else "…"))

    def crash(self):
        if 1 in self.live:
            self.manager.stop(1, crash=True)
            self.lost.add(1)
            self.note("Đã ngắt Seeder A • Theo dõi chuyển nguồn trong Nhật ký")

    def stop_all(self):
        self.stage = ""
        self.stopping = True
        for i in list(self.manager.jobs):
            if i:
                self.manager.stop(i)
        self.note("Đang dừng các tiến trình…")

    def ended(self, i, code):
        self.manager.jobs.pop(i, None)
        self.live.discard(i)
        expected = i in self.manager.cancelled
        if not expected and code:
            self.lost.add(i)
            self.fail(NAMES[i] + " dừng bất thường. Xem Nhật ký để kiểm tra cổng, nguồn và PostgreSQL.")
        self.states[i] = "Mất kết nối" if i in self.lost else "Đã tắt"
        self.record(NAMES[i], f"Thoát ({code})")

    def event_line(self, i, line):
        self.record(NAMES[i], line)
        now = time.monotonic()
        if "listening=" in line or "Tracker listening at" in line or "Sharing verified chunks peer_id=" in line:
            self.live.add(i)
            if i and self.role.currentIndex():
                self.states[0] = "Đã phản hồi"
            self.states[i] = "Đang tải" if i >= 3 else "Trực tuyến"
            self.note(NAMES[i] + " đã kết nối")
        if self.role.currentIndex() and ("RPC register_peer" in line or "RPC heartbeat" in line):
            for j, name in enumerate(IDS[1:], 1):
                if name in line:
                    self.states[j] = "Đã đăng ký"
                    self.beats[j] = now
        if "RPC unregister_peer" in line:
            for j, name in enumerate(IDS[1:], 1):
                if name in line:
                    self.states[j] = "Đã rời"
        if "RPC heartbeat" in line:
            for j, name in enumerate(IDS):
                if name in line:
                    self.beats[j] = now
        sent = re.search(r"Sent chunk=\d+ bytes=(\d+)", line)
        if sent:
            self.tx[i] += int(sent[1])
        match = re.search(r"Chunk (\d+) OK ← Seeder (\S+)", line)
        if i >= 3 and match and match[2] in IDS:
            idx, src = int(match[1]), IDS.index(match[2])
            if self.role.currentIndex():
                self.states[src] = "Đã gửi"
            self.parts[i][idx] = src
            self.edges[src, i] = now
            self.rx[i] += min(CHUNK, self.meta["file_size"]-CHUNK*idx)
            self.recent.appendPlainText(f"{time.strftime('%H:%M:%S')}   {NAMES[src]}  →  {NAMES[i]}    •    Chunk {idx} đúng SHA-256")
        resumed = re.search(r"Chunk (\d+) đã có và hợp lệ", line)
        if resumed and i >= 3:
            self.parts[i][int(resumed[1])] = 0
        credit = re.search(r"TFT credit peer=(\S+) verified_bytes=(\d+)", line)
        if credit:
            self.credits[i, credit[1]] = (int(credit[2]), now)
        if "TFT grant" in line:
            self.grants.appendPlainText(NAMES[i]+"   "+line.split("TFT grant")[-1])
        if "[FAILOVER]" in line:
            self.recent.appendPlainText("Chuyển nguồn  •  " + line.split("[FAILOVER]")[-1])
            if i == 3 and "Seeder-A" in line:
                self.failover = True
        if "Downloaded and sharing verified file:" in line:
            self.done.add(i)
            self.states[i] = "Đã ghép"
            self.note(NAMES[i]+" đã xác minh SHA-256 toàn tệp và đang chia sẻ")


    def demo(self):
        if self.manager.jobs or self.busy or self.stopping:
            return self.note("Dừng tất cả và chờ các tiến trình thoát trước khi chạy demo mới.")
        self.show_page(0)
        self.temp.setChecked(True)
        for port, rate, workers, _, _ in self.rows:
            workers.setValue(2)
            rate.setValue(384)
        self.stage = "file"
        self.failover = False
        self.deadline = time.monotonic()+180
        self.sample()

    def advance(self, now):
        if now > self.deadline:
            return self.fail("Demo quá 180 giây. Xem nhật ký để kiểm tra.")
        if self.stage == "tracker" and 0 in self.live:
            self.stage = "seeds"
            self.start(1)
            self.start(2)
        elif self.stage == "seeds" and {1, 2} <= self.live:
            self.stage = "receive"
            self.start(3)
        elif self.stage == "receive" and len(self.parts[3]) >= self.total*.4:
            self.crash()
            self.stage = "fallback"
        elif self.stage == "fallback" and 3 in self.done:
            if not self.failover or set(self.parts[3].values()) != {1, 2}:
                return self.fail("Chưa ghi nhận đủ hai nguồn và sự kiện failover.")
            self.stage = "expire"
            self.manager.stop(2)
            self.expire = now+6
            self.note("Peer C đã ghép đúng • Chờ hết TTL của hai Seeder gốc")
        elif self.stage == "expire" and now >= self.expire and not {1, 2}.intersection(self.manager.jobs):
            self.stage = "reshare"
            self.start(4)
        elif self.stage == "reshare" and 4 in self.done:
            self.stage = ""
            if set(self.parts[4].values()) != {3} or len(self.parts[4]) != self.total:
                return self.fail("Chưa xác minh đủ chunk từ C sang D.")
            for i in (3, 4):
                path = self.folder / NAMES[i] / self.meta["file_id"] / "completed" / self.source.name
                if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != self.meta["file_id"]:
                    return self.fail("Tệp đầu ra sai SHA-256.")
            report = {"file_id": self.meta["file_id"], "bytes": self.meta["file_size"],
                      "verified": True, "failover": self.failover,
                      "sources": {NAMES[i]: [NAMES[self.parts[i][j]] for j in range(self.total)]
                                  for i in (3, 4)}}
            try:
                (self.folder / "demo.json").write_text(json.dumps(report, indent=2), encoding="utf8")
                (self.folder / "events.log").write_text("\n".join(self.lines), encoding="utf8")
            except OSError as error:
                return self.fail(str(error))
            self.note("Demo đạt  •  A và B → C  •  Chuyển nguồn thành công  •  C → D  •  Hai tệp đúng SHA-256")

    def tick(self):
        now = time.monotonic()
        if self.stopping:
            if not any(self.manager.jobs):
                if 0 in self.manager.jobs:
                    if 0 not in self.manager.cancelled:
                        self.manager.stop(0)
                elif not self.busy:
                    self.stopping = False
                    self.note("Đã dừng tất cả")
                    if self.closing:
                        self.close()
                        return
        elif self.stage:
            self.advance(now)
        role = self.role.currentIndex()
        idle = not (self.manager.jobs or self.busy or self.stopping or self.stage)
        self.role.setEnabled(idle)
        self.network_box.setEnabled(idle)
        self.graph.update()
        self.temp.setEnabled(not self.manager.jobs and not self.stage)
        self.demo_btn.setEnabled(not (self.manager.jobs or self.stage or self.busy or self.stopping))
        for i, (port, rate, workers, status, action) in enumerate(self.rows):
            running = i in self.manager.jobs
            for field in (port, rate, workers):
                field.setEnabled(not running and not self.stage and (not role or role == i+1 or (not i and field is port and idle)))
            status.setText(self.states[i] if role in (0, i+1) else "Máy khác")
            action.setEnabled(not self.busy and not self.stage and not self.stopping and role in (0, i+1))
            action.setText("Dừng" if running else "Bật" if i < 3 else "Tải và seed")
        self.metrics[0].setText(("1 local" if self.live else "0 local") if role else f"{len(self.live - {0})} / 4")
        self.metrics[3].setText(str(sum(len(x) for x in self.parts.values())))
        for i, (summary, plot) in self.maps.items():
            count = len(self.parts[i])
            summary.setText(f"{count} / {self.total} chunk   •   {count*100/max(1,self.total):.0f}%   •   {self.states[i]}")
            plot.update()
        elapsed = now-self.last_tick
        if elapsed >= 1:
            self.last_tick = now
            sample = tuple(sum(series)/elapsed/1024 for series in (self.rx, self.tx))
            self.history.append(sample)
            for index, value in enumerate(sample, 1):
                self.metrics[index].setText(f"{value:.0f} KiB/s")
            rows = []
            for (receiver, source), (score, seen) in sorted(self.credits.items(), key=lambda x: (x[0][0], -x[1][0])):
                if now-seen < 60:
                    rows.append(f"{NAMES[receiver]}  ←  {source}     •     {score/1024:.1f} KiB    •    cập nhật {now-seen:.0f}s trước")
            self.ranks.setText("\n".join(rows) or "Chưa có đóng góp gần đây")
            self.bandwidth.setText("Gửi trong giây vừa qua   •   " + "    ".join(
                f"{NAMES[i]}  {self.tx[i]/elapsed/1024:.0f} KiB/s" for i in range(1, 5)))
            self.rx, self.tx = [0]*5, [0]*5
            self.speed.update()

    def closeEvent(self, event):
        if self.manager.jobs or self.busy:
            event.ignore()
            self.closing = True
            self.stop_all()
        else:
            event.accept()


def run():
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    window = Studio()
    window.show()
    if '--demo' in sys.argv:
        QTimer.singleShot(250, window.demo)
    sys.exit(app.exec())

