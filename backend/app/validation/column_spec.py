"""포털이 게시한 컬럼 정의(데이터 항목 정보)와 파일 헤더를 연결한다.

data.go.kr 상세 페이지의 '데이터 항목(컬럼) 정보' 표 한 줄 = ColumnSpec 하나.
규칙(rules/column_spec.py)은 ColumnSpecs 로 '이 컬럼은 숫자형이고 최대 4자리' 같은 정보를 얻는다.
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class SpecType(StrEnum):
    NUMERIC = "NUMERIC"
    CHAR = "CHAR"
    VARCHAR = "VARCHAR"
    OTHER = "OTHER"


_TYPE_RE = re.compile(r"\(([A-Z0-9_]+)\)")
_NOT_APPLICABLE = {"", "-", "해당없음", "해당 없음", "없음"}


@dataclass(frozen=True)
class ColumnSpec:
    name: str
    data_type: SpecType
    data_type_label: str  # 포털 표기 그대로 (예: '숫자형(NUMERIC)')
    max_length: int | None
    format: str | None  # 표현방식 (예: '9|99', 'YYYY'). 해당없음이면 None
    unit: str | None
    description: str = ""

    @classmethod
    def from_portal(cls, raw: dict[str, Any]) -> "ColumnSpec":
        label = str(raw.get("data_type") or "").strip()
        m = _TYPE_RE.search(label)
        code = m.group(1) if m else label.upper()
        data_type = SpecType(code) if code in SpecType.__members__ else SpecType.OTHER
        max_len = str(raw.get("max_length") or "").replace(",", "").strip()
        fmt = str(raw.get("format") or "").strip()
        unit = str(raw.get("unit") or "").strip()
        return cls(
            name=str(raw.get("name") or "").strip(),
            data_type=data_type,
            data_type_label=label,
            max_length=int(max_len) if max_len.isdigit() else None,
            format=None if fmt in _NOT_APPLICABLE else fmt,
            unit=None if unit in _NOT_APPLICABLE else unit,
            description=str(raw.get("description") or "").strip(),
        )

    def describe(self) -> str:
        parts = [self.data_type_label or self.data_type.value]
        if self.max_length:
            parts.append(f"최대 {self.max_length}")
        if self.format:
            parts.append(f"표현방식 {self.format}")
        if self.unit:
            parts.append(f"단위 {self.unit}")
        return " · ".join(parts)


def normalize_name(name: str) -> str:
    """컬럼명 비교용: 공백·괄호 표기 차이를 무시 ('열차 번호' == '열차번호')."""
    return re.sub(r"[\s_]+", "", name).lower()


@dataclass
class ColumnSpecs:
    """파일 컬럼 index → 포털 컬럼 정의 매칭 결과."""

    by_index: dict[int, ColumnSpec] = field(default_factory=dict)
    unmatched_specs: list[ColumnSpec] = field(default_factory=list)  # 정의돼 있지만 파일에 없음
    unmatched_columns: list[int] = field(default_factory=list)  # 파일에 있지만 정의에 없음
    available: bool = False  # 포털에 컬럼 정의가 있었는가

    def get(self, index: int) -> ColumnSpec | None:
        return self.by_index.get(index)


def match_specs(header: list[str], raw_specs: list[dict[str, Any]] | None) -> ColumnSpecs:
    specs = [ColumnSpec.from_portal(r) for r in (raw_specs or []) if r.get("name")]
    if not specs:
        return ColumnSpecs()
    remaining = {normalize_name(s.name): s for s in reversed(specs)}  # 같은 이름이면 앞의 정의 우선
    result = ColumnSpecs(available=True)
    for i, h in enumerate(header):
        spec = remaining.pop(normalize_name(h), None)
        if spec is not None:
            result.by_index[i] = spec
        else:
            result.unmatched_columns.append(i)
    left = {id(s) for s in remaining.values()}
    result.unmatched_specs = [s for s in specs if id(s) in left]  # 정의 순서 유지
    return result
