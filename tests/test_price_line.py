from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from marketmonitor.config import Item, Settings
from marketmonitor.monitor import Quote, Watch
from marketmonitor.price_line import label_centers, positions
from marketmonitor.widget import Widget


@pytest.mark.parametrize(
    "price,expected",
    [
        ("152.35", (0, 2 / 3, 1, 12.35 / 15)),
        ("135", (0.25, 0.75, 1, 0)),
        ("160", (0, 0.5, 0.75, 1)),
        ("150", (0, 2 / 3, 1, 2 / 3)),
        ("155", (0, 2 / 3, 1, 1)),
        ("140", (0, 2 / 3, 1, 0)),
    ],
)
def test_proportions(price, expected):
    levels = (D(140), D(150), D(155))
    assert positions(levels, D(price)) == pytest.approx(expected)


def test_partial():
    assert positions((None, None, None), D(10)) is None
    assert positions((D(1), None, D(3)), None) == (0, None, 1, None)
    assert positions((None, D(0), None), D(0)) == (None, 0.5, None, 0.5)
    assert positions((None, None, D(1)), D(2)) == (None, None, 0.5, 1)
    assert positions((D(90), None, D(110)), D(100)) == (0, None, 1, 0.5)


@pytest.mark.parametrize("ticks", [[8, 9, 10], [190, 191, 192], [30, 33, 170]])
def test_label_spacing(ticks):
    a, b, c = label_centers(ticks, [24, 36, 24], 200)
    assert a >= 12 and b - a >= 36 and c - b >= 36 and c <= 188


def test_widget_chart():
    app = QApplication.instance() or QApplication([])
    watch = Watch(Item("ABC", lower_price="90", target_price="100", upper_price="110"))
    controller = SimpleNamespace(s=Settings(), watches={"ABC": watch})
    widget = Widget(controller)
    widget.show()
    try:
        app.processEvents()
        row = widget.box.itemAt(0).widget()
        assert row.chart.isVisible() and row.chart.coords[-1] is None
        assert row.chart.labels == ("90.00", "100.00", "110.00")
        watch.quote = Quote(D(105), 1)
        widget.refresh()
        assert row.chart.coords[-1] == 0.75
        assert "110.00" in row.toolTip() and "110.00" not in row.header.text()
        watch.item = Item(
            "ABC",
            lower_price="1234567.891",
            target_price="1234567.892",
            upper_price="1234567.893",
        )
        widget.refresh()
        app.processEvents()
        assert row.chart.labels == ("1,234,567.891", "1,234,567.892", "1,234,567.893")
        assert row.chart.width() >= sum(row.chart.widths) + 12
        watch.item = Item("ABC", lower_price="95000", upper_price="100000")
        widget.refresh()
        assert row.chart.ids == [0, 2]
        assert row.chart.labels[0] == "95,000"
        watch.item = Item("ABC")
        widget.refresh()
        assert not row.chart.isVisible()
    finally:
        widget.hide()
        widget.deleteLater()
