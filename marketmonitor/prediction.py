import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def parse_prediction(text):
    sections = {}
    trends = {}
    current = day = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            current = None
            index = re.match(
                r"\[1\.\s*내일 예상 KOSPI\s*200\]\s*(\d{4}-\d{2}-\d{2})", line
            )
            fund = re.search(r"\((122630|252670)\s*,", line)
            if index:
                current = "^KS200"
                try:
                    day = date.fromisoformat(index[1])
                except ValueError:
                    raise ValueError("예측일을 확인하세요.") from None
            elif fund:
                current = fund[1] + ".KS"
            if current:
                if current in sections:
                    raise ValueError(f"{current} 예측이 중복되었습니다.")
                sections[current] = {}
        elif current and line.startswith("-"):
            label, _, value = line.partition(":")
            if current.endswith(".KS") and re.fullmatch(
                r"-\s*trend\s*여부\s*", label, re.I
            ):
                trend = value.strip()
                if current in trends or trend not in ("순행", "역행", "중립"):
                    raise ValueError(f"{current}의 trend 여부를 확인하세요.")
                trends[current] = trend
                continue
            key = re.search(r"\b(q25|mode|q75)\b", label)
            if not key:
                continue
            number = re.fullmatch(
                r"((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*원?", value.strip()
            )
            if not number or key[1] in sections[current]:
                raise ValueError(f"{current} {key[1]} 가격을 확인하세요.")
            sections[current][key[1]] = Decimal(number[1].replace(",", ""))

    predictions = {}
    for ticker in ("^KS200", "122630.KS", "252670.KS"):
        values = sections.get(ticker, {})
        if len(values) != 3:
            raise ValueError(f"{ticker}의 q25, mode, q75가 모두 필요합니다.")
        low, high = values["q25"], values["q75"]
        if ticker == "252670.KS":
            low, high = high, low
        if not 0 < low < values["mode"] < high:
            raise ValueError(f"{ticker}의 가격 범위와 순서를 확인하세요.")
        if trends.get(ticker) in ("역행", "중립"):
            try:
                low = (low * Decimal("0.98")).quantize(Decimal("0.01"), ROUND_HALF_UP)
                high = (high * Decimal("1.02")).quantize(Decimal("0.01"), ROUND_HALF_UP)
            except InvalidOperation:
                raise ValueError(f"{ticker}의 가격 범위를 확인하세요.") from None
        predictions[ticker] = (low, values["mode"], high)
    return day, predictions, trends
