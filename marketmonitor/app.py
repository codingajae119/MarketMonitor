from ctypes.wintypes import MSG
from dataclasses import replace
from functools import partial
from time import time

from PySide6.QtCore import (
    QAbstractNativeEventFilter,
    QObject,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import config, notifications, quotes
from .dialogs import Manager, Preferences
from .monitor import Watch
from .widget import Widget, fmt


def icon():
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor("#16273f"))
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(2, 2, 60, 60, 16, 16)
    painter.setPen(QPen(QColor("#58e2bd"), 6, Qt.SolidLine, Qt.RoundCap))
    for line in [(11, 43, 25, 26), (25, 26, 36, 36), (36, 36, 53, 16)]:
        painter.drawLine(*line)
    painter.end()
    return QIcon(pix)


class Power(QAbstractNativeEventFilter):
    def __init__(self, c):
        super().__init__()
        self.c = c

    def nativeEventFilter(self, kind, message):
        if bytes(kind) == b"windows_generic_MSG":
            msg = MSG.from_address(int(message))
            if msg.message == 0x218 and msg.wParam == 18:
                self.c.resume()
        return False


class Controller(QObject):
    finished = Signal(object, object)

    def __init__(self, s, items):
        super().__init__()
        self.s = s
        self.items = items
        self.stopping = False
        self.watches = {i.ticker: Watch(i) for i in items if i.enabled}
        self.dialogs = {}
        self.previews = {}
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(10)
        self.finished.connect(self.receive, Qt.QueuedConnection)
        self.widget = Widget(self)
        self.tray = QSystemTrayIcon(icon(), self)
        self.tray.setToolTip("MarketMonitor")
        self.menu = QMenu()
        self.show_action = self.menu.addAction("위젯 표시")
        self.show_action.setCheckable(True)
        self.show_action.triggered.connect(self.visible)
        self.alert_action = self.menu.addAction("알림 활성화")
        self.alert_action.setCheckable(True)
        self.alert_action.triggered.connect(
            lambda on: self.apply(replace(self.s, alerts=on), self.items)
        )
        self.menu.addAction("지금 새로고침", lambda: self.tick(True))
        self.menu.addAction("종목 관리", lambda: self.open(Manager))
        self.menu.addAction("환경설정", lambda: self.open(Preferences))
        self.menu.addSeparator()
        self.menu.addAction("종료", self.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.clicked)
        self.tray.show()
        self.sync()
        self.widget.setVisible(s.visible)
        if not items:
            self.open(Manager)
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.power = Power(self)
        QApplication.instance().installNativeEventFilter(self.power)
        self.last_resume = 0
        self.tick()

    def run(self, fn, done=None):
        def worker():
            try:
                result = fn()
            except Exception as e:
                config.log_error(e)
                result = e
            self.finished.emit(done, result)

        if not self.stopping:
            self.pool.start(worker)

    def receive(self, done, result):
        if done and not self.stopping:
            done(result)

    def query(self, ticker, done):
        self.run(partial(quotes.fetch, ticker), done)

    def preview(self, ticker, done):
        watch = self.watches.get(ticker)
        # A replacement watch must never consume the old watch's response.
        key = watch if watch and watch.busy is not None else ticker
        if key in self.previews:
            self.previews[key].append(done)
            return
        self.previews[key] = [done]
        if key == ticker:
            self.query(ticker, partial(self.preview_done, ticker))

    def preview_done(self, key, result):
        for callback in self.previews.pop(key, []):
            callback(result)

    def resume(self):
        if time() - self.last_resume > 2:
            self.last_resume = time()
            self.tick(True, True)

    def tick(self, force=False, resume=False):
        if self.stopping:
            return
        now = time()
        for symbol, w in self.watches.items():
            if symbol in self.previews:
                if w.end and now >= w.end:
                    w.close()
                if force:
                    w.due = now
                continue
            if w.tick(now, self.s.poll_interval_seconds, force, resume):
                self.query(symbol, partial(self.complete, w))
        self.refresh()

    def complete(self, w, result):
        self.preview_done(w, result)
        if self.watches.get(w.item.ticker) is not w:
            return
        self.notify(w, w.finish(result, time(), self.s))
        self.refresh()

    def notify(self, w, events):
        if not events:
            return
        message = " · ".join([f"{w.item.name} {fmt(w.last)}", *events])
        if self.s.toast:
            self.run(partial(notifications.toast, message))
        if self.s.sound:
            self.run(notifications.sound)
        if self.s.ntfy:
            self.run(partial(notifications.post, self.s, message))

    def open(self, kind):
        dialog = self.dialogs.get(kind)
        if not dialog or not dialog.isVisible():
            dialog = kind(self)
            self.dialogs[kind] = dialog
        dialog.showNormal()
        dialog.raise_()
        dialog.activateWindow()

    def clicked(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.visible(not self.widget.isVisible())

    def visible(self, on=True):
        if on != self.s.visible and not self.apply(
            replace(self.s, visible=on), self.items
        ):
            return
        self.widget.setVisible(on)
        if on:
            self.widget.fit()
            self.widget.raise_()

    def position(self):
        self.apply(
            replace(self.s, position=(self.widget.x(), self.widget.y())), self.items
        )

    def sync(self):
        self.alert_action.setChecked(self.s.alerts)
        self.show_action.setChecked(self.s.visible)

    def refresh(self):
        self.widget.refresh()
        manager = self.dialogs.get(Manager)
        if manager and manager.isVisible():
            for row in manager.rows:
                row.update_price()

    def apply(self, s, items):
        changed = s.startup != self.s.startup
        try:
            config.validate(items)
            if changed:
                notifications.startup(s.startup)
            try:
                config.save(s, items)
            except OSError:
                if changed:
                    notifications.startup(self.s.startup)
                raise
        except (ValueError, OSError) as e:
            self.sync()
            config.log_error(e)
            QMessageBox.warning(None, "설정 저장 실패", f"{config.PATH}\n{e}")
            return False
        previous = self.s
        self.s, self.items = s, items
        now = time()
        watches = {}
        for i in items:
            if not i.enabled:
                continue
            w = self.watches.get(i.ticker) or Watch(i)
            watches[i.ticker] = w
            if w.end and now >= w.end:
                w.close()
            if not s.visible or not s.alerts or not s.highlight:
                w.yellow = 0
            if w.item != i:
                self.notify(w, w.edit(i, now, s))
            if (
                previous.poll_interval_seconds != s.poll_interval_seconds
                and not w.closed_until
                and not w.retries
            ):
                w.due = w.received + s.poll_interval_seconds
        self.watches = watches
        self.sync()
        self.tick()
        return True

    def quit(self):
        if self.stopping:
            return
        self.stopping = True
        self.timer.stop()
        self.position()
        self.tray.hide()
        self.widget.hide()
        self.pool.clear()
        QApplication.instance().removeNativeEventFilter(self.power)
        QApplication.quit()
