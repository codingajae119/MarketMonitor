from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from marketmonitor import config, notifications
from marketmonitor.app import Controller
from marketmonitor.config import Item, Settings, load, save
from marketmonitor.dialogs import Manager, Preferences
from marketmonitor.monitor import Quote


@pytest.mark.parametrize("interval", [4, 5, 60, 3600, 3601, True])
def test_settings(interval):
    if interval in (5, 60, 3600):
        assert Settings(interval).poll_interval_seconds == interval
    else:
        with pytest.raises(ValueError):
            Settings(interval)


@pytest.mark.parametrize(
    "low,target,high",
    [("90", None, "90"), (None, "111", "110"), ("NaN", None, None), ("1", "1.00", "2")],
)
def test_invalid(low, target, high):
    with pytest.raises(ValueError):
        Item("A", "", True, low, target, high)


def test_storage(tmp_path):
    path = tmp_path / "config.json"
    s = Settings(position=(0, -50))
    items = [Item(" nvda ", "엔비디아", False, "90", None, "110"), Item("A")]
    save(s, items, path)
    save(replace(s, theme="라이트"), items, path)
    original = path.read_bytes()
    with pytest.raises(ValueError):
        save(s, [*items, Item("NVDA")], path)
    with (
        patch("os.replace", side_effect=PermissionError),
        pytest.raises(PermissionError),
    ):
        save(s, [], path)
    assert list(tmp_path.iterdir()) == [path] and path.read_bytes() == original
    assert load(path) == (replace(s, theme="라이트"), items)
    for raw in ["{", '{"settings":{},"instruments":[{"ticker":"A"},{"ticker":" a "}]}']:
        path.write_text(raw)
        with pytest.raises(ValueError):
            load(path)
        assert path.read_text() == raw


def test_logs(tmp_path):
    old = tmp_path / f"{date.today() - timedelta(days=14)}.log"
    old.touch()
    config.log_error(OSError("secret"), tmp_path)
    assert not old.exists()
    assert "secret" not in next(tmp_path.iterdir()).read_text()


def test_post():
    with patch.object(notifications, "build_opener") as opener:
        call = opener.return_value.open
        call.return_value.__enter__.return_value.status = 200
        assert notifications.post(Settings(topic="example", priority="High"), "한글")
        request = call.call_args.args[0]
        assert request.data == "한글".encode() and request.headers["Priority"] == "4"
        assert request.full_url == "https://ntfy.sh/example"


def test_ui(tmp_path):
    app = QApplication.instance() or QApplication([])
    pending = []
    path = tmp_path / "config.json"
    with (
        patch.object(config, "save", lambda s, items: save(s, items, path)),
        patch.object(Controller, "query", lambda self, symbol, cb: pending.append(cb)),
        patch.object(Controller, "run") as send,
    ):
        c = Controller(Settings(), [])
        try:
            m = c.dialogs[Manager]
            a = m.rows[0]
            a.ticker.setText("ABC")
            a.inputs[-1].setText("110")
            a.preview()
            pending.pop()(Quote(Decimal(115), 1))
            assert not send.called
            a.commit()
            pending.pop()(Quote(Decimal(95), 2))
            assert not send.called
            m.add(None)
            b = m.rows[1]
            b.ticker.setText("DEF")
            b.preview()
            pending.pop()(Quote(Decimal(50), 3))
            b.commit()
            b.inputs[-1].setText("999")
            a.inputs[3].setText("100")
            a.commit()
            assert load(path)[1][1].upper_price is None
            b.cancel()
            assert not b.inputs[-1].text()
            m.move_row(b, -1)
            assert c.items[0].ticker == "DEF"
            a.enabled.setChecked(False)
            a.commit()
            assert "ABC" not in c.watches
            a.enabled.setChecked(True)
            a.commit()
            pending.pop()(Quote(Decimal(115), 4))
            assert send.call_count == 2
            c.open(Preferences)
            prefs = c.dialogs[Preferences]
            prefs.fields["poll_interval_seconds"].setText("5")
            prefs.commit()
            assert load(path) == (c.s, c.items) and c.s.poll_interval_seconds == 5
            c.visible(False)
            assert not c.widget.isVisible() and c.timer.isActive()
            app.processEvents()
        finally:
            m.close()
            c.quit()


def test_opacity_save_reopen_and_cancel(tmp_path):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "config.json"
    with (
        patch.object(config, "save", lambda s, items: save(s, items, path)),
        patch.object(Controller, "query"),
    ):
        c = Controller(Settings(), [Item("TEST")])
        try:
            for text, expected in [("40", 40), ("65%", 65), ("100", 100)]:
                c.open(Preferences)
                d = c.dialogs[Preferences]
                field = d.fields["opacity"]
                field.selectAll()
                QTest.keyClicks(field, text)
                assert c.widget.windowOpacity() == pytest.approx(
                    expected / 100, abs=1 / 255
                )
                assert d.slider.value() == expected
                button = next(
                    b for b in d.findChildren(QPushButton) if b.text() == "저장"
                )
                QTest.mouseClick(button, Qt.LeftButton)
                app.processEvents()
                assert not d.isVisible()
                assert load(path)[0].opacity == c.s.opacity == expected
                c.open(Preferences)
                reopened = c.dialogs[Preferences]
                assert reopened.fields["opacity"].text() == str(expected)
                reopened.slider.setValue(15)
                assert reopened.fields["opacity"].text() == "15"
                reopened.close()
                assert c.widget.preview_opacity is None
                c.widget.sync_opacity(False)
                assert c.widget.windowOpacity() == pytest.approx(
                    expected / 100, abs=1 / 255
                )
                assert load(path)[0].opacity == expected
        finally:
            c.quit()
