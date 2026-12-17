from datetime import datetime
from html import escape
from time import time

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QFrame, QLabel, QToolTip, QVBoxLayout, QWidget

from .config import FIELDS
from .price_line import PriceLine, level_text


def fmt(n):
    if n is None:
        return "—"
    if not n:
        return "0.00"
    if abs(n.adjusted()) > 12:
        return str(n)
    digits = max(2, min(12, -n.as_tuple().exponent, 6 - n.adjusted()))
    if abs(n) >= 1000 and digits > 2 and -n.as_tuple().exponent > 6:
        digits = 2
    if abs(n) >= 1000 and n == int(n):
        digits = 0
    text = f"{n:,.{digits}f}"
    if digits > 2:
        whole, fraction = text.split(".")
        return whole + "." + fraction.rstrip("0").ljust(2, "0")
    return text


def render(w, now, s, dark):
    i = w.item
    q = w.quote
    name = i.name
    price = fmt(q.price if q else None)
    levels = tuple(getattr(i, k) for k in FIELDS)
    low, target, high = map(level_text, levels)
    pct = "—"
    muted = "#a5b4c9" if dark else "#526076"
    color = muted
    if q and q.previous:
        change = (q.price / q.previous - 1) * 100
        pct = f"{change:+.2f}%"
        if change > 0:
            color = "#ff747d" if dark else "#ce2334"
        if change < 0:
            color = "#72b0ff" if dark else "#1659c1"
    warning = ' <font color="#e6a332">⚠</font>' if w.warning else ""
    text = f"""<table cellspacing="4" width="100%"><tr>
 <td><b>{escape(name)}</b>{warning}</td><td align="right"><b>&nbsp;{price}</b></td>
 <td align="right"><font color="{color}">&nbsp;{pct}</font></td></tr></table>"""
    status = "상태 불명"
    if w.closed_until:
        status = "장 종료" if now < w.closed_until else "첫 시세 대기"
    elif q and q.session.continuous:
        status = "연속 거래"
    elif w.end:
        status = "거래 중"
    stamp = (
        datetime.fromtimestamp(w.received).strftime("%Y-%m-%d %H:%M:%S") if q else "—"
    )
    tip = f"""{i.alias or (q.title if q else "") or i.ticker} ({i.ticker})
현재가　{price} {q.currency if q else ""}
전일 종가　{fmt(q.previous if q else None)}
등락률　{pct}
상단　{high}
예상값　{target}
하단　{low}
시장 상태　{status}
최종 갱신　{stamp}"""
    if w.warning:
        tip += "\n" + w.warning + (" · 마지막 가격 표시 중" if q else "")
    data = (levels, q.price if q else None, bool(w.warning))
    return text, "<pre>" + escape(tip) + "</pre>", w.bar(now, s) or "transparent", data


class PriceRow(QFrame):
    def __init__(self):
        super().__init__(objectName="priceRow")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 1, 6, 4)
        layout.setSpacing(0)
        self.header = QLabel()
        self.header.setTextFormat(Qt.RichText)
        self.header.setTextInteractionFlags(Qt.NoTextInteraction)
        self.chart = PriceLine()
        layout.addWidget(self.header)
        layout.addWidget(self.chart)

    def configure(self, text, tip, color, data, dark, size):
        self.setStyleSheet(f"#priceRow {{border-left:4px solid {color};}}")
        self.header.setText(text)
        self.setToolTip(tip)
        self.chart.configure(data, dark, size)
        self.show()


class Widget(QWidget):
    def __init__(self, controller):
        super().__init__(
            None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        )
        self.c = controller
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.panel = QWidget(objectName="panel")
        layout.addWidget(self.panel)
        self.box = QVBoxLayout(self.panel)
        self.box.setContentsMargins(7, 7, 7, 7)
        self.box.setSpacing(3)
        self.drag = None
        self.preview_opacity = None
        self.cache = None
        self.refresh()
        rect = QGuiApplication.primaryScreen().availableGeometry()
        pos = controller.s.position
        self.move(
            QPoint(*pos)
            if pos
            else QPoint(rect.right() - self.width() - 18, rect.top() + 18)
        )
        self.fit()

    def fit(self):
        screen = (
            QGuiApplication.screenAt(self.geometry().center())
            or QGuiApplication.primaryScreen()
        )
        r = screen.availableGeometry()
        self.move(
            max(r.left(), min(self.x(), r.right() - self.width() + 1)),
            max(r.top(), min(self.y(), r.bottom() - self.height() + 1)),
        )

    def refresh(self):
        s = self.c.s
        dark = s.theme == "다크" or (
            s.theme == "시스템"
            and QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        )
        now = time()
        rows = [render(w, now, s, dark) for w in self.c.watches.values()] or [
            ("표시할 종목이 없습니다<br>트레이 → 종목 관리", "", "transparent", None)
        ]
        self.sync_opacity()
        key = (rows, dark, s.font_size)
        if self.cache == key:
            return
        self.cache = key
        bg, fg = ("#152133", "#f3f7fc") if dark else ("#f5f8fc", "#14243b")
        self.panel.setStyleSheet(
            f'#panel {{ background:{bg}; border-radius:14px; }} QLabel {{color:{fg}; font: {s.font_size}pt "Malgun Gothic";}}'
        )
        while self.box.count() > len(rows):
            self.box.takeAt(0).widget().deleteLater()
        for j, row in enumerate(rows):
            if j == self.box.count():
                self.box.addWidget(PriceRow())
            self.box.itemAt(j).widget().configure(*row, dark, s.font_size)
        self.box.activate()
        self.layout().activate()
        self.adjustSize()
        if self.isVisible() and self.drag is None:
            self.fit()

    def preview(self, percent):
        self.preview_opacity = percent
        self.sync_opacity()

    def sync_opacity(self, hovered=None):
        if hovered is None:
            hovered = self.underMouse() and self.geometry().contains(QCursor.pos())
        percent = self.preview_opacity
        if percent is None:
            percent = 100 if hovered else self.c.s.opacity
        # Qt quantizes window opacity to an 8-bit alpha value.
        if abs(self.windowOpacity() - percent / 100) >= 1 / 255:
            self.setWindowOpacity(percent / 100)
            self.update()

    def enterEvent(self, e):
        self.sync_opacity(True)

    def leaveEvent(self, e):
        self.sync_opacity(False)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            QToolTip.hideText()
            self.move(e.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, e):
        if self.drag is not None:
            self.drag = None
            self.fit()
            self.c.position()

    def closeEvent(self, e):
        e.ignore()
        self.c.visible(False)
