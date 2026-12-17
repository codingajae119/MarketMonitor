from datetime import datetime
from decimal import Decimal, InvalidOperation
from threading import Lock
from time import time
from zoneinfo import ZoneInfo

from .monitor import Quote, Session


class UnknownTicker(Exception):
    pass


calendar_lock = Lock()


def session(meta, now):
    if meta.get("instrumentType") == "CRYPTOCURRENCY":
        return Session(continuous=True)
    market = meta.get("exchangeName")
    if market in ("NMS", "NYQ", "PCX", "NGM", "NCM", "ASE", "BTS", "SNP", "DJI", "NIM"):
        key = "XNYS"
    elif market in ("KSC", "KOE"):
        key = "XKRX"
    else:
        return Session()
    import exchange_calendars as xc

    with calendar_lock:
        cal = xc.get_calendar(key)
        day = datetime.fromtimestamp(now, cal.tz).date()
        try:
            today = cal.date_to_session(str(day), direction="previous")
            tomorrow = cal.next_session(today)
        except ValueError:
            return Session()
        start = cal.session_open(today)
        end = cal.session_close(today)
        next_open = cal.session_open(tomorrow)
        if meta.get("hasPrePostMarketData"):
            periods = meta.get("currentTradingPeriod", {})
            try:
                tz = ZoneInfo(meta["exchangeTimezoneName"])
                pre = periods["pre"]["start"].astimezone(tz)
                post = periods["post"]["end"].astimezone(tz)
                start = start.tz_convert(tz).replace(hour=pre.hour, minute=pre.minute)
                next_open = next_open.tz_convert(tz).replace(
                    hour=pre.hour, minute=pre.minute
                )
                end = end.tz_convert(tz).replace(hour=post.hour, minute=post.minute)
            except (AttributeError, KeyError, TypeError):
                return Session()
    return Session(start.timestamp(), end.timestamp(), next_open.timestamp())


def decimal(value):
    try:
        n = Decimal(str(value))
        if n.is_finite():
            return n
    except InvalidOperation:
        pass


def normalize(meta, points, now):
    candidates = []
    for stamp, value in [
        *points,
        (meta.get("regularMarketTime"), meta.get("regularMarketPrice")),
    ]:
        price = decimal(value)
        if hasattr(stamp, "timestamp"):
            stamp = stamp.timestamp()
        if (
            price is not None
            and isinstance(stamp, (int, float))
            and 0 < stamp <= now + 60
        ):
            candidates.append((stamp, price))
    if not candidates:
        raise ValueError("가격 없음")
    stamp, price = max(reversed(candidates), key=lambda pair: pair[0])
    return Quote(
        price,
        stamp,
        decimal(meta.get("previousClose", meta.get("chartPreviousClose"))),
        meta.get("currency", ""),
        session(meta, now),
        meta.get("longName") or meta.get("shortName") or "",
    )


def fetch(symbol):
    import yfinance as yf
    from curl_cffi.requests.exceptions import HTTPError

    yf.config.debug.hide_exceptions = False
    try:
        return history(yf, symbol)
    except HTTPError as exc:
        if getattr(exc.response, "status_code", None) == 404:
            raise UnknownTicker from None
        raise


def history(yf, symbol):
    ticker = yf.Ticker(symbol)
    try:
        frame = ticker.history(
            interval="1m",
            period="1d",
            prepost=True,
            auto_adjust=False,
            actions=False,
            timeout=8,
        )
    except (yf.exceptions.YFPricesMissingError, yf.exceptions.YFTzMissingError) as exc:
        if "not found" in str(exc).lower() or "no timezone" in str(exc).lower():
            raise UnknownTicker from None
        frame = ticker.history(
            interval="1d", period="5d", auto_adjust=False, actions=False, timeout=8
        )
    points = list(frame.Close.dropna().tail(1).items())
    return normalize(ticker.history_metadata, points, time())
