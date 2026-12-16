import time
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPainterPath
from PySide6.QtWidgets import QWidget
from gui.process_manager import NAMES

COLORS = ["#9171ee", "#367cf6", "#00ad94", "#ec9448", "#ac63ce"]
CENTER = Qt.AlignmentFlag.AlignCenter


class Plot(QWidget):
    def __init__(self, studio, kind):
        super().__init__()
        self.studio, self.kind = studio, kind
        self.setMinimumHeight({"network": 225, "speed": 120, "chunks": 60}[kind])

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            getattr(self, self.kind)(p, self.width(), self.height())
        finally:
            p.end()

    def network(self, p, w, h):
        s = self.studio
        now = time.monotonic()
        pts = [QPointF(w*x, h*y) for x, y in
               ((.50, .18), (.18, .43), (.82, .43), (.33, .81), (.67, .81))]
        for x in range(10, w, 18):
            for y in range(8, h, 18):
                p.fillRect(x, y, 2, 2, QColor(s.border))
        for i in range(1, 5):
            color = COLORS[0] if i in s.live and 0 in s.live else s.border
            p.setPen(QPen(QColor(color), 1.4, Qt.PenStyle.DashLine))
            p.drawLine(pts[0], pts[i])
            if now - s.beats.get(i, 0) < 1:
                p.setBrush(QColor(color))
                p.drawEllipse(pts[i] + (pts[0]-pts[i]) * (now-s.beats[i]), 4, 4)
        for (a, b), start in s.edges.items():
            if now-start > 2.5:
                continue
            p.setPen(QPen(QColor(COLORS[a]), 3))
            p.drawLine(pts[a], pts[b])
            if now-start < 1.3:
                p.setBrush(QColor(COLORS[a]))
                for offset in (0, .45):
                    p.drawEllipse(pts[a]+(pts[b]-pts[a])*(((now-start)*.85+offset)%1), 6, 6)
        for i, point in enumerate(pts):
            x, y = point.x(), point.y()
            color = "#f16369" if i in s.lost else COLORS[i] if i in s.live else s.muted
            p.setPen(QPen(QColor(color), 1.5))
            p.setBrush(QColor(s.panel))
            p.drawRoundedRect(QRectF(x-57, y-29, 114, 58), 13, 13)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x-41, y-9), 4, 4)
            p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            p.setPen(QColor(s.ink))
            p.drawText(QRectF(x-39, y-22, 88, 24), CENTER, NAMES[i])
            p.setFont(QFont("Segoe UI", 9))
            p.setPen(QColor(color))
            p.drawText(QRectF(x-56, y, 112, 23), CENTER, s.states[i])

    def speed(self, p, w, h):
        s = self.studio
        top = max(256, max(max(pair) for pair in s.history))
        p.setPen(QColor(s.muted))
        p.drawText(2, 14, f"{top:.0f} KiB/s")
        for i in range(4):
            p.fillRect(0, 24+int((h-44)*i/3), w, 1, QColor(s.border))
        for series in range(2):
            path = QPainterPath()
            for i, pair in enumerate(s.history):
                pt = QPointF(i*w/59, h-20-(h-44)*pair[series]/top)
                (path.moveTo if i == 0 else path.lineTo)(pt)
            p.setPen(QPen(QColor(COLORS[series+1]), 2.4))
            p.drawPath(path)
        p.setPen(QColor(s.muted))
        p.drawText(1, h-2, "−60 s")
        p.drawText(w-60, h-2, "Bây giờ")

    def chunks(self, p, w, h):
        s = self.studio
        total = s.total or 32
        cols = min(total, max(1, w//13))
        rows = max(1, h//12)
        count = min(total, cols*rows)
        rows = (count+cols-1)//cols
        for i in range(count):
            left, right = i*total//count, (i+1)*total//count
            group = [s.parts[self.node].get(j) for j in range(left, right)]
            color = s.border if None in group else COLORS[group[0]]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(i%cols*w/cols, i//cols*h/rows, w/cols-3,
                                     min(28, h/rows-3)), 3, 3)

