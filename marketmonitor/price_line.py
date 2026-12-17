from decimal import Decimal

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


def level_text(value):
    """Keep distinct thresholds readable even when quotes use fewer decimals."""
    if value is None:
        return "—"
    if not value:
        return "0.00"
    if abs(value.adjusted()) > 12:
        return str(value)
    whole, _, fraction = format(value, ",f").partition(".")
    fraction = fraction.rstrip("0")
    if not fraction and value.copy_abs() >= 1000:
        return whole
    return whole + "." + fraction.ljust(2, "0")


def positions(levels, price):
    """Return fractional coordinates on a shared price axis, including breakouts."""
    anchors = [x for x in levels if x is not None]
    if not anchors:
        return None
    lo, hi = anchors[0], anchors[-1]
    if lo == hi:
        # A lone reference has no natural range. Keep it centered.
        radius = max(
            abs(lo) * Decimal("0.05"), abs(price - lo) if price is not None else 0
        )
        radius = radius or Decimal(1)
        lo, hi = lo - radius, hi + radius
    elif price is not None:
        lo, hi = min(lo, price), max(hi, price)
    return tuple(
        None if x is None else float((x - lo) / (hi - lo)) for x in (*levels, price)
    )


def label_centers(ticks, widths, width):
    # Preserve tick positions even if the captions have to move apart.
    centers = []
    left = 0
    for x, size in zip(ticks, widths, strict=True):
        center = max(x, left + size / 2)
        centers.append(center)
        left = center + size / 2 + 6
    right = width
    for j in reversed(range(len(centers))):
        centers[j] = min(centers[j], right - widths[j] / 2)
        right = centers[j] - widths[j] / 2 - 6
    return centers


class PriceLine(QWidget):
    def configure(self, data, dark, font_size):
        if not data:
            self.hide()
            return
        levels, price, self.stale = data
        self.above = price is not None and levels[2] is not None and price >= levels[2]
        self.below = price is not None and levels[0] is not None and price <= levels[0]
        self.coords = positions(levels, price)
        if not self.coords:
            self.hide()
            return
        self.dark = dark
        self.labels = tuple(map(level_text, levels))
        self.setFont(QFont("Malgun Gothic", max(8, round(font_size * 0.78))))
        self.unit = self.fontMetrics().height()
        self.ids = [i for i, t in enumerate(levels) if t is not None]
        self.widths = [
            self.fontMetrics().horizontalAdvance(self.labels[i]) + 4 for i in self.ids
        ]
        self.setMinimumWidth(
            max(200, self.unit * 13, sum(self.widths) + 6 * (len(self.ids) - 1))
        )
        self.setFixedHeight(round(self.unit * 2.35))
        self.show()
        self.update()

    def paintEvent(self, event):
        ticks, marker = self.coords[:3], self.coords[3]
        unit = self.unit
        y = unit * 0.6
        pad = max(unit * 1.45, min(max(self.widths) / 2, self.width() * 0.22))
        span = self.width() - 2 * pad
        colors = (
            ("#80baff", "#c5cfdd", "#ff929b")
            if self.dark
            else ("#185bb5", "#495a72", "#bd3043")
        )
        track = "#647892" if self.dark else "#99aabe"
        dot = "#48e4bf" if self.dark else "#008269"
        if self.above:
            dot = "#ff535e" if self.dark else "#d62139"
        elif self.below:
            dot = "#418aff" if self.dark else "#1659c1"
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(track), 2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(pad, y), QPointF(pad + span, y))
        xs = [pad + span * ticks[i] for i in self.ids]
        centers = label_centers(xs, self.widths, self.width())
        for i, x, c, w in zip(self.ids, xs, centers, self.widths, strict=True):
            p.setPen(QPen(QColor(colors[i]), 2, Qt.SolidLine, Qt.RoundCap))
            h = unit * (0.45 if i == 1 else 0.33)
            if marker is not None and abs(marker - ticks[i]) * span < unit * 0.5:
                h = unit * 0.54
            p.drawLine(QPointF(x, y - h), QPointF(x, y + h))
            if abs(c - x) > 3:
                p.setPen(QPen(QColor(track), 1))
                p.drawLine(QPointF(x, y + h), QPointF(c, unit * 1.23))
            p.setPen(QColor(colors[i]))
            p.drawText(
                QRectF(c - w / 2, unit * 1.25, w, unit * 1.1),
                Qt.AlignCenter,
                self.labels[i],
            )
        if marker is not None:
            p.setPen(QPen(QColor("#152133" if self.dark else "#f5f8fc"), 2))
            p.setBrush(QColor(track if self.stale else dot))
            p.drawEllipse(QPointF(pad + marker * span, y), unit * 0.39, unit * 0.39)
        p.end()
