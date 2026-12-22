from dataclasses import replace
from datetime import datetime
from decimal import Decimal as D

import pytest

from marketmonitor.config import Item, Settings
from marketmonitor.monitor import DOWN, FALL, RISE, UP, Quote, Session, Watch
from marketmonitor.quotes import normalize, session

s = Settings()
off = replace(s, alerts=False)
item = Item("A", "", True, "90", "100", "110")


def feed(w, price, t=0, settings=s, session=None):
    return w.finish(Quote(D(price), t, session=session or Session()), t, settings)


@pytest.mark.parametrize(
    "prices,expected",
    [
        ([110], [[UP]]),
        ([115], [[UP]]),
        ([90], [[DOWN]]),
        ([85], [[DOWN]]),
        ([105, 110, 115, 110, 109, 110], [[], [UP], [], [], [], [UP]]),
        ([95, 90, 85, 90, 91, 89], [[], [DOWN], [], [], [], [DOWN]]),
        ([98, 100, 100, 102], [[], [RISE], [], []]),
        ([102, 100, 98], [[], [FALL], []]),
        ([98, 100, 98], [[], [RISE], []]),
        ([100, 101], [[], []]),
        ([95, 115], [[], [RISE, UP]]),
        ([105, 85], [[], [FALL, DOWN]]),
    ],
)
def test_edges(prices, expected):
    w = Watch(item)
    assert [feed(w, p, i * 360) for i, p in enumerate(prices)] == expected


def test_hidden_tracks_prices_without_alerts_or_cooldown():
    w = Watch(item)
    feed(w, 95)
    hidden = replace(s, visible=False, ntfy=True, topic="test")
    assert feed(w, 115, 1, hidden) == []
    assert feed(w, 115, 2) == []
    assert feed(w, 95, 3) == [FALL]


def test_empty_and_independent():
    w = Watch(Item("A"))
    assert not feed(w, 80) and not feed(w, 120)
    a, b = Watch(item), Watch(replace(item, ticker="B"))
    feed(a, 99)
    feed(b, 101)
    assert feed(a, 101) == [RISE]
    assert feed(b, 99) == [FALL]
    assert feed(a, 85) == [DOWN]
    assert a.bar(1, s) == "#418aff"


@pytest.mark.parametrize("times", [[299], [180, 200]])
def test_cooldown(times):
    w = Watch(item)
    feed(w, 99)
    assert feed(w, 101) == [RISE]
    for t in times:
        assert not feed(w, 99 if w.last > 100 else 101, t)
        assert w.bar(t + 10, s) == "#eab308"
        assert not w.bar(t + 30, s)
    assert feed(w, 99 if w.last > 100 else 101, 300) == (
        [RISE] if len(times) == 1 else [FALL]
    )


def test_edit():
    w = Watch(item)
    feed(w, 105)
    assert w.edit(replace(item, upper_price="104"), 1, s) == [UP]
    assert not w.edit(replace(w.item, alias="new"), 2, s)
    w = Watch(replace(item, upper_price="120", target_price="110"))
    feed(w, 105)
    assert not w.edit(item, 1, s)
    assert feed(w, 99, 2) == [FALL]


@pytest.mark.parametrize(
    "p,q,r,t,u,event", [(95, 115, 116, 109, 110, UP), (105, 85, 84, 91, 90, DOWN)]
)
def test_mute(p, q, r, t, u, event):
    w = Watch(item)
    feed(w, p)
    assert not feed(w, q, 1, off)
    assert not w.bar(1, off) and w.bar(1, s) and not w.cooldown
    assert not feed(w, r, 2)
    assert not feed(w, t, 3) and not w.bar(3, s)
    assert feed(w, u, 4) == [event]


@pytest.mark.parametrize(
    "target,price,events", [("103", 104, [RISE]), ("100.00", 99, [])]
)
def test_target_reset(target, price, events):
    w = Watch(item)
    feed(w, 99)
    feed(w, 101)
    assert not w.edit(replace(item, target_price=target), 120, s)
    assert feed(w, price, 180) == events


@pytest.mark.parametrize("prices", [[95, 115, 105], [95, 101, 115, 105]])
def test_bar_priority(prices):
    w = Watch(item)
    for p in prices:
        feed(w, p)
        if p == 115:
            assert w.bar(0, s) == "#ff535e"
    assert not w.bar(1, s)


def test_failures():
    w = Watch(item)
    feed(w, 95)
    for now, due in [(60, 61), (61, 63), (63, 123)]:
        assert w.tick(now, 60)
        assert not w.finish(None, now, s)
        assert w.warning and w.last == 95 and w.due == due
        assert not w.tick(due - 0.1, 60)
    assert feed(w, 115, 123) == [RISE, UP]
    assert not w.warning
    assert not feed(w, 95, 100) and w.last == 115


@pytest.mark.parametrize("price,events", [(105, [UP]), (99, [])])
def test_pending(price, events):
    w = Watch(replace(item, target_price=None))
    feed(w, 105)
    w.finish(None, 1, s)
    assert not w.edit(replace(w.item, upper_price="100"), 2, s)
    assert not w.bar(2, s)
    assert feed(w, price, 3) == events


@pytest.mark.parametrize("last", [95, 115, 101, 85])
@pytest.mark.parametrize("first", [115, 95])
def test_closed(last, first):
    w = Watch(item)
    day = Session(1, 50, 100)
    feed(w, 99, 2, session=day)
    feed(w, last, 3, session=day)
    assert not w.tick(50, 60) and not w.bar(50, s)
    assert w.tick(60, 60, True)
    assert not feed(w, last, 60, session=day)
    assert not w.bar(60, s) and w.last is None and w.quote.price == last
    assert w.tick(100, 60)
    assert not w.finish(None, 100, s)
    assert feed(w, first, 101, session=Session(100, 150, 200)) == (
        [UP] if first == 115 else []
    )
    assert not feed(w, first, 102)


def test_closed_edit():
    w = Watch(replace(item, target_price=None))
    assert not feed(w, 105, 55, session=Session(1, 50, 100))
    assert not w.edit(replace(w.item, upper_price="100"), 59, s)
    assert not feed(w, 105, 60, session=Session(1, 50, 100))
    assert not w.finish(None, 100, s)
    assert feed(w, 105, 101) == [UP]
    assert not feed(w, 106, 102)


def test_resume():
    w = Watch(item)
    feed(w, 95)
    assert w.tick(100, 60, True, True)
    assert feed(w, 115, 101) == [RISE, UP]
    assert w.tick(200, 60)
    assert not w.tick(300, 60, True, True)
    assert not feed(w, 80, 301) and w.last == 115
    assert w.tick(302, 60)
    assert feed(w, 115, 303, session=Session(300, 500, 600)) == [UP]


@pytest.mark.parametrize("price", [105, 116])
@pytest.mark.parametrize("failure", [False, True])
def test_delay(price, failure):
    w = Watch(item)
    feed(w, 115)
    assert w.tick(60, 60)
    assert not w.tick(120, 60) and w.warning
    if failure:
        w.finish(None, 120, s)
    assert not w.bar(120, off) and not w.bar(120, s)
    assert not feed(w, price, 121) and not w.warning
    assert bool(w.bar(121, s)) == (price == 116)


def test_extended():
    day = Session(1, 900, 1000)
    w = Watch(item)
    feed(w, 99, 1, session=day)
    assert feed(w, 101, 2, session=day) == [RISE]
    assert not feed(w, 99, 62, session=day) and w.bar(62, s) == "#eab308"
    assert feed(w, 115, 63, session=day) == [UP]
    for t in [300, 700]:
        assert not feed(w, 116, t, session=day) and w.bar(t, s) == "#ff535e"


def test_metadata():
    meta = {
        "regularMarketTime": 10,
        "regularMarketPrice": 123.28,
        "instrumentType": "CRYPTOCURRENCY",
    }
    q = normalize(meta, [(11, 124.47), (12, float("nan"))], 12)
    assert q.price == D("124.47") and q.session.continuous
    assert normalize(meta, [(9, 115)], 11).price == D("123.28")
    with pytest.raises(ValueError):
        normalize({}, [(10, float("inf"))], 12)


def test_us_extended_weekend():
    pre = datetime.fromisoformat("2026-12-18T04:00:00-05:00")
    post = datetime.fromisoformat("2026-12-18T20:00:00-05:00")
    meta = {
        "exchangeName": "NMS",
        "hasPrePostMarketData": True,
        "exchangeTimezoneName": "America/New_York",
        "currentTradingPeriod": {"pre": {"start": pre}, "post": {"end": post}},
    }
    periods = session(meta, post.timestamp() + 10)
    assert periods.start == pre.timestamp() and periods.end == post.timestamp()
    assert (
        periods.reopen
        == datetime.fromisoformat("2026-12-21T04:00:00-05:00").timestamp()
    )
    w = Watch(item)
    assert not w.finish(
        Quote(D(115), post.timestamp() - 10, session=periods), post.timestamp() + 10, s
    )
    assert not w.tick(periods.reopen - 1, 60)
    assert w.tick(periods.reopen, 60)
    assert not w.finish(Quote(D(115), post.timestamp() - 10), periods.reopen, s)
    assert w.last is None and w.warning


def test_korean_calendar():
    start = datetime.fromisoformat("2026-12-17T09:00:00+09:00").timestamp()
    periods = session({"exchangeName": "KSC"}, start)
    assert periods.start == start
    assert (
        periods.end == datetime.fromisoformat("2026-12-17T15:30:00+09:00").timestamp()
    )
    assert session({"exchangeName": "CCY"}, start) == Session()
