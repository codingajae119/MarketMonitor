import json
import os
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "config.json"
RANGES = {
    "poll_interval_seconds": (5, 3600),
    "cross_cooldown_minutes": (0, 525600),
    "font_size": (7, 48),
    "opacity": (10, 100),
}


@dataclass(frozen=True)
class Settings:
    poll_interval_seconds: int = 60
    cross_cooldown_minutes: int = 5
    theme: str = "다크"
    font_size: int = 11
    opacity: int = 85
    visible: bool = True
    position: tuple | None = None
    startup: bool = False
    alerts: bool = True
    toast: bool = True
    sound: bool = True
    highlight: bool = True
    ntfy: bool = False
    topic: str = ""
    priority: str = "Default"

    def __post_init__(self):
        for k, v in vars(self).items():
            if k == "position":
                if v is not None:
                    if (
                        not isinstance(v, (list, tuple))
                        or len(v) != 2
                        or any(type(i) is not int or abs(i) > 10**7 for i in v)
                    ):
                        raise ValueError("위치 오류")
                    object.__setattr__(self, k, tuple(v))
            elif type(v) is not self.__annotations__[k]:
                raise ValueError(f"{k} 형식 오류")
        for k, (a, b) in RANGES.items():
            if not a <= getattr(self, k) <= b:
                raise ValueError(f"{k} 범위 {a}~{b}")
        if self.theme not in THEMES or self.priority not in PRIORITIES:
            raise ValueError("테마 또는 우선순위 오류")
        if (self.ntfy or self.topic) and not re.fullmatch(
            "[A-Za-z0-9_-]{1,64}", self.topic
        ):
            raise ValueError("토픽은 영문, 숫자, _, - 조합으로 1~64자입니다.")


THEMES = ["다크", "라이트", "시스템"]
PRIORITIES = ["Min", "Low", "Default", "High", "Max"]
FIELDS = ["lower_price", "target_price", "upper_price"]
LABELS = ["하단", "예상값", "상단"]


@dataclass(frozen=True)
class Item:
    ticker: str
    alias: str = ""
    enabled: bool = True
    lower_price: Decimal | None = None
    target_price: Decimal | None = None
    upper_price: Decimal | None = None

    @property
    def name(self):
        return self.alias or self.ticker

    def __post_init__(self):
        if (
            not isinstance(self.ticker, str)
            or not self.ticker.strip()
            or not isinstance(self.alias, str)
            or type(self.enabled) is not bool
        ):
            raise ValueError("티커와 종목 정보를 확인하세요.")
        object.__setattr__(self, "ticker", self.ticker.strip().upper())
        last = None
        prev = ""
        for key, label in zip(FIELDS, LABELS, strict=False):
            val = getattr(self, key)
            if val is None:
                continue
            try:
                if not isinstance(val, (str, Decimal)):
                    raise ValueError
                price = Decimal(val)
                if not price.is_finite():
                    raise ValueError
            except (InvalidOperation, ValueError):
                raise ValueError(f"{label}에 유한한 숫자를 입력하세요.") from None
            if last is not None and last >= price:
                raise ValueError(f"{prev} < {label} 순서로 입력하세요.")
            object.__setattr__(self, key, price)
            last, prev = price, label


def validate(items):
    seen = {}
    for i, item in enumerate(items, 1):
        if item.ticker in seen:
            raise ValueError(
                f"이미 등록된 티커입니다. {seen[item.ticker]}행과 {i}행을 확인하세요. 비활성 종목은 기존 행에서 사용을 켜세요."
            )
        seen[item.ticker] = i


def load(path=PATH):
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return Settings(), []
    data = json.loads(raw)
    if (
        not isinstance(data, dict)
        or set(data) != {"settings", "instruments"}
        or not isinstance(data["instruments"], list)
    ):
        raise ValueError("설정 구조 오류")
    items = [Item(**i) for i in data["instruments"]]
    validate(items)
    return Settings(**data["settings"]), items


def save(settings, items, path=PATH):
    validate(items)
    data = dict(settings=asdict(settings), instruments=[asdict(i) for i in items])
    with NamedTemporaryFile(
        "w",
        encoding="utf8",
        dir=path.parent,
        prefix=".config-",
        suffix=".tmp",
        delete=False,
    ) as tmp:
        name = Path(tmp.name)
        try:
            json.dump(data, tmp, ensure_ascii=False, indent=2, default=str)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            os.replace(name, path)
        finally:
            tmp.close()
            name.unlink(missing_ok=True)


def log_error(error=None, folder=ROOT / "logs"):
    try:
        folder.mkdir(exist_ok=True)
        today = date.today()
        for file in folder.glob("????-??-??.log"):
            if (
                re.fullmatch(r"\d{4}-\d{2}-\d{2}", file.stem)
                and file.stem < (today - timedelta(days=13)).isoformat()
            ):
                file.unlink(missing_ok=True)
        if error:
            with (folder / f"{today}.log").open("a", encoding="utf8") as out:
                print(datetime.now().time(), type(error).__name__, file=out)
    except OSError:
        pass
