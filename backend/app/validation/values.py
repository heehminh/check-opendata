"""셀 값 분류기. 문자열 하나를 보고 어떤 타입/형식인지 판정한다."""

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class ValueType(StrEnum):
    EMPTY = "empty"
    NUMBER = "number"
    DATE = "date"
    DATETIME = "datetime"
    YEAR_MONTH = "year_month"
    TIME = "time"
    TEXT = "text"


@dataclass(frozen=True)
class Classified:
    type: ValueType
    fmt: str | None = None  # 같은 타입 안에서의 표기 형식 (예: 날짜 'YYYY-MM-DD' vs 'YYYY.MM.DD')
    valid: bool = True  # 형식은 맞지만 값이 불가능한 경우 False (예: 2023-02-30)
    number: float | None = None
    year: int | None = None
    month: int | None = None
    day: int | None = None

    @property
    def is_open_end_sentinel(self) -> bool:
        """'무기한' 을 뜻하는 관례적 날짜 (예: 9999-12-31, 2999-12-31, 2199-12-31)."""
        return self.year is not None and self.year >= 2100 and self.month == 12 and self.day == 31


_NUM_PLAIN = re.compile(r"^[+-]?(\d+(\.\d+)?|\.\d+)$")
_NUM_COMMA = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$")
_DATE = re.compile(r"^(\d{4})([-./])(\d{1,2})\2(\d{1,2})\.?$")
_DATETIME = re.compile(r"^(\d{4})([-./])(\d{1,2})\2(\d{1,2})[ T](\d{1,2}):(\d{2})(:(\d{2})(\.\d+)?)?$")
_YEAR_MONTH = re.compile(r"^(\d{4})([-./])(\d{1,2})\.?$")
_TIME = re.compile(r"^(\d{1,2}):(\d{2})(:(\d{2}))?$")

MISSING_TOKENS = frozenset({"-", "--", ".", "null", "none", "nan", "n/a", "na", "#n/a", "없음", "해당없음", "미상"})


def classify(raw: str) -> Classified:
    v = raw.strip()
    if not v:
        return Classified(ValueType.EMPTY)

    if _NUM_PLAIN.match(v):
        return Classified(ValueType.NUMBER, fmt="plain", number=float(v))
    if _NUM_COMMA.match(v):
        return Classified(ValueType.NUMBER, fmt="comma", number=float(v.replace(",", "")))

    if m := _DATETIME.match(v):
        y, sep, mo, d, hh, mm, ss = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5), m.group(6), m.group(8)
        valid = _valid_date(int(y), int(mo), int(d)) and _valid_time(int(hh), int(mm), int(ss or 0))
        return Classified(ValueType.DATETIME, fmt=f"YYYY{sep}MM{sep}DD hh:mm", valid=valid, year=int(y),
                          month=int(mo), day=int(d))
    if m := _DATE.match(v):
        y, sep, mo, d = m.group(1), m.group(2), m.group(3), m.group(4)
        return Classified(ValueType.DATE, fmt=f"YYYY{sep}MM{sep}DD", valid=_valid_date(int(y), int(mo), int(d)),
                          year=int(y), month=int(mo), day=int(d))
    if m := _YEAR_MONTH.match(v):
        y, sep, mo = m.group(1), m.group(2), m.group(3)
        # '2023.12' 같은 값은 소수와 구분되지 않으므로 숫자 판정이 먼저 이루어진다
        return Classified(ValueType.YEAR_MONTH, fmt=f"YYYY{sep}MM", valid=1 <= int(mo) <= 12, year=int(y))
    if m := _TIME.match(v):
        valid = _valid_time(int(m.group(1)), int(m.group(2)), int(m.group(4) or 0))
        return Classified(ValueType.TIME, fmt="hh:mm", valid=valid)

    return Classified(ValueType.TEXT)


def _valid_time(h: int, m: int, s: int) -> bool:
    # 24:00(:00) 은 '하루의 끝'을 뜻하는 관례적 표기로 허용
    return (h < 24 and m < 60 and s < 60) or (h == 24 and m == 0 and s == 0)


def _valid_date(y: int, m: int, d: int) -> bool:
    try:
        date(y, m, d)
        return True
    except ValueError:
        return False


def is_missing_token(raw: str) -> bool:
    return raw.strip().lower() in MISSING_TOKENS
