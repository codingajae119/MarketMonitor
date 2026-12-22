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


@pytest.mark.parametrize("trend", ["역행", "중립"])
def test_trend_prices(trend):
    report = (
        REPORT.replace("790.84", "813.95\n  - 주간 trend (m4_prob_up): 0.6094 (상승)")
        .replace("53,670.00 (출처: naver_fchart)", "56,720.00\n  - trend 여부: 순행")
        .replace("110.00 (출처: naver_fchart)", f"103.00\n  - trend 여부: {trend}")
        .replace("122.42", "113.25")
        .replace("112.89", "107.86")
        .replace("103.91", "102.69")
    )
    _, prices, trends = parse_prediction(report)
    assert trends == {"122630.KS": "순행", "252670.KS": trend}
    assert prices["^KS200"] == tuple(map(Decimal, ("746.20", "780.46", "812.75")))
    assert prices["122630.KS"] == tuple(
        map(Decimal, ("47611.09", "52261.29", "56643.38"))
    )
    assert prices["252670.KS"] == tuple(map(Decimal, ("100.64", "107.86", "115.52")))
    _, prices, _ = parse_prediction(report.replace("순행", trend))
    assert prices["122630.KS"] == tuple(
        map(Decimal, ("46658.87", "52261.29", "57776.25"))
    )
    with pytest.raises(ValueError, match="trend"):
        parse_prediction(report.replace("순행", "오류"))
