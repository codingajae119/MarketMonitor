from dataclasses import dataclass, field
from decimal import Decimal

from .config import Item, Settings

UP = "상단 도달"
DOWN = "하단 이탈"
RISE = "예상값 상향 돌파"
FALL = "예상값 하향 돌파"


@dataclass(frozen=True)
class Session:
    start: float = 0
    end: float = 0
    reopen: float = 0
    continuous: bool = False


@dataclass(frozen=True)
class Quote:
    price: Decimal
    stamp: float
    previous: Decimal | None = None
    currency: str = ""
    session: Session = Session()
    title: str = ""


def boundary(item, q):
    if item.upper_price is not None and q >= item.upper_price:
        return UP
    if item.lower_price is not None and q <= item.lower_price:
        return DOWN
    return None


def compare(item, p, q, pending):
    edge = boundary(item, q)
    if p is not None and edge not in pending and boundary(item, p) == edge:
        edge = None
    target = item.target_price
    cross = None
    if p is not None and target is not None:
        if p < target <= q:
            cross = RISE
        if p > target >= q:
            cross = FALL
    return cross, edge


@dataclass(eq=False)
class Watch:
    item: Item
    quote: Quote | None = None
    received: float = 0
    last: Decimal | None = None
    pending: set = field(default_factory=set)
    yellow: float = 0
    cooldown: float = 0
    warning: str = ""
    due: float = 0
    busy: float | None = None
    retries: int = 0
    closed_until: float = 0
    end: float = 0
    reopen: float = 0
    obsolete: bool = False

    def close(self):
        self.last = None
        self.yellow = 0
        self.closed_until = self.reopen
        self.due = self.reopen
        self.end = 0
        self.warning = ""
        self.retries = 0

    def tick(self, now, interval, force=False, resume=False):
        if self.end and now >= self.end:
            self.close()
        if self.busy is not None:
            if resume:
                self.obsolete = True
            if now - self.busy >= interval and now >= self.closed_until:
                self.warning = "조회 지연"
            return False
        if not force and now < self.due:
            return False
        if force:
            self.retries = 0
        self.busy = now
        return True

    def finish(self, result, now, s):
        started = self.busy
        self.busy = None
        if self.end and now >= self.end:
            self.close()
        if self.obsolete:
            self.obsolete = False
            self.due = now
            return []
        if (
            isinstance(result, Quote)
            and result.price.is_finite()
            and (not self.quote or result.stamp >= self.quote.stamp)
        ):
            session = result.session
            if session.end:
                self.end, self.reopen = session.end, session.reopen
                if now >= self.end:
                    self.close()
                elif now < session.start:
                    self.reopen = session.start
                    self.close()
                elif self.quote and self.quote.stamp < session.start:
                    self.last = None
                    self.yellow = 0
            if now < self.closed_until or result.stamp >= max(
                session.start, self.closed_until
            ):
                self.quote = result
                self.received = now
                self.warning = ""
                self.retries = 0
                if now < self.closed_until:
                    return []
                self.closed_until = 0
                interval = s.poll_interval_seconds
                base = (
                    started if started is not None and now - started < interval else now
                )
                self.due = base + interval
                return self.evaluate(result.price, now, s)
        self.warning = "조회 실패"
        self.retries += 1
        if now < self.closed_until:
            self.due = self.closed_until
        elif self.retries <= 2:
            self.due = now + self.retries
        else:
            self.due = now + s.poll_interval_seconds
            self.retries = 0
        return []

    def edit(self, item, now, s):
        if self.item.target_price != item.target_price:
            self.cooldown = 0
        if self.item.upper_price != item.upper_price:
            self.pending.add(UP)
        if self.item.lower_price != item.lower_price:
            self.pending.add(DOWN)
        self.item = item
        if self.last is not None and not self.warning:
            return self.evaluate(self.last, now, s)
        if not self.quote:
            self.due = now
        return []

    def evaluate(self, q, now, s: Settings):
        cross, edge = compare(self.item, self.last, q, self.pending)
        self.last = q
        self.pending.clear()
        if not s.visible:
            self.yellow = 0
            return []
        if boundary(self.item, q):
            self.yellow = 0
        elif cross and s.alerts and s.highlight:
            self.yellow = now + 30
        if not s.alerts or not (s.toast or s.sound or s.ntfy):
            return []
        events = []
        if cross and now >= self.cooldown:
            events.append(cross)
            self.cooldown = now + 60 * s.cross_cooldown_minutes
        if edge:
            events.append(edge)
        return events

    def bar(self, now, s):
        if self.last is None or self.warning or not s.alerts or not s.highlight:
            return ""
        return {UP: "#ff535e", DOWN: "#418aff"}.get(
            boundary(self.item, self.last), "#eab308" if self.yellow > now else ""
        )
