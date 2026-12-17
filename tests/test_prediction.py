from decimal import Decimal
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from marketmonitor.config import Item
from marketmonitor.dialogs import Manager, PredictionDialog
from marketmonitor.prediction import parse_prediction

REPORT = """
[기준일 (오늘)] 2026-12-17
  - KOSPI 200 오늘 종가: 790.84
[1. 내일 예상 KOSPI 200] 2026-12-18 (금)
  - 하단 (q25): 746.20
  - mode      : 780.46
  - 상단 (q75): 812.75
[2. KOSPI 200 변화율 (예상 / 오늘 종가 - 1)]
  - 하단(q25) : -0.056446 (-5.64%)
  - mode    : -0.013124 (-1.31%)
  - 상단(q75) : +0.027701 (+2.77%)
[3. KODEX 레버리지 (122630, +2x)]
  - 오늘 종가: 53,670.00 (출처: naver_fchart)
  - KOSPI 하단(q25)  (-11.29%): 47,611.09원
  - KOSPI mode     (-2.62%): 52,261.29원
  - KOSPI 상단(q75)  (+5.54%): 56,643.38원
[4. KODEX 200선물인버스2X (252670, -2x)]
  - 오늘 종가: 110.00 (출처: naver_fchart)
  - KOSPI 하단(q25)  (+11.29%): 122.42원
  - KOSPI mode     (+2.62%): 112.89원
  - KOSPI 상단(q75)  (-5.54%): 103.91원
"""


@pytest.mark.parametrize(
    "bad",
    [
        "",
        REPORT * 2,
        REPORT.replace("47,611", "4,7611"),
        REPORT.replace("112.89", "123"),
    ],
)
def test_invalid_report(bad):
    with pytest.raises(ValueError):
        parse_prediction(bad)


def test_import():
    app = QApplication.instance() or QApplication([])
    c = Mock(
        items=[
            Item("^KS200"),
            Item("122630.KS", "레버", False),
            Item("252670.KS"),
            Item("A"),
        ],
        watches={},
    )
    manager = Manager(c)
    dialog = PredictionDialog(manager)
    dialog.source.setPlainText(REPORT)
    assert "2026-12-18" in dialog.preview.text()
    c.apply.assert_not_called()
    c.apply.return_value = False
    dialog.save.click()
    assert manager.rows[0].item.target_price is None
    c.apply.return_value = True
    dialog.save.click()
    assert c.apply.call_args.args[1] == [
        Item("^KS200", "", True, "746.20", "780.46", "812.75"),
        Item("122630.KS", "레버", False, "47611.09", "52261.29", "56643.38"),
        Item("252670.KS", "", True, "103.91", "112.89", "122.42"),
        Item("A"),
    ]
    assert manager.rows[2].item.lower_price == Decimal("103.91")
    manager.close()
    app.processEvents()
