"""컬럼 프로파일: 각 컬럼의 값 분류 결과와 추론된 타입. 여러 규칙이 공유한다."""

from collections import Counter
from dataclasses import dataclass, field

from app.parsing.table import Table
from app.validation.values import Classified, ValueType, classify, is_missing_token

# 숫자처럼 보여도 '양'이 아닌 식별자 성격의 컬럼 (이상치 검사 제외)
IDENTIFIER_HINTS = (
    "코드", "번호", "id", "ID", "연도", "년도", "년", "월", "일자", "우편", "전화", "순번", "순서", "no", "No",
)


ROW_SEQUENCE_NAMES = frozenset({"순번", "연번", "번호", "일련번호", "no", "no.", "seq", "index", "idx", "순서"})


@dataclass
class ColumnProfile:
    index: int
    name: str
    values: list[str]
    classified: list[Classified]
    non_empty: int
    type_counts: Counter[ValueType]
    inferred_type: ValueType  # 비어있지 않은 값의 일정 비율 이상이 같은 타입이면 그 타입, 아니면 TEXT
    dominant_ratio: float
    format_counts: Counter[str] = field(default_factory=Counter)

    @property
    def fill_ratio(self) -> float:
        return self.non_empty / len(self.values) if self.values else 0.0

    @property
    def is_row_sequence(self) -> bool:
        """행 번호 역할만 하는 컬럼인가 (예: 순번 1,2,3,...).

        값이 모두 고유한 정수이고 대부분 1씩 증가하며, 0/1 부터 시작하거나 컬럼명이 순번류여야 한다.
        (열차번호 3001, 3002 처럼 우연히 연속인 값과 구분)
        """
        if self.inferred_type != ValueType.NUMBER or self.non_empty != len(self.values) or len(self.values) < 2:
            return False
        try:
            nums = [int(v.strip()) for v in self.values]
        except ValueError:
            return False
        if len(set(nums)) != len(nums):
            return False
        if nums[0] not in (0, 1) and self.name.strip().lower() not in ROW_SEQUENCE_NAMES:
            return False
        steps = sum(1 for a, b in zip(nums, nums[1:], strict=False) if b - a == 1)
        return steps / (len(nums) - 1) >= 0.95

    @property
    def looks_like_identifier(self) -> bool:
        if any(h in self.name for h in IDENTIFIER_HINTS):
            return True
        # 앞자리 0 이 있는 숫자(예: 0012)는 코드값
        return any(v.strip().startswith("0") and len(v.strip()) > 1 and "." not in v for v in self.values[:500])


def build_profiles(table: Table, type_ratio: float) -> list[ColumnProfile]:
    profiles = []
    for idx, name in enumerate(table.header):
        values = table.column_values(idx)
        classified = [classify(v) for v in values]
        counts: Counter[ValueType] = Counter(
            c.type for c, v in zip(classified, values, strict=True)
            if c.type != ValueType.EMPTY and not is_missing_token(v)
        )
        non_empty = sum(1 for c in classified if c.type != ValueType.EMPTY)
        total = sum(counts.values())
        inferred, ratio = ValueType.TEXT, 0.0
        if total:
            top, top_count = counts.most_common(1)[0]
            ratio = top_count / total
            if ratio >= type_ratio:
                inferred = top
        fmt_counts: Counter[str] = Counter(
            c.fmt for c in classified if c.type == inferred and c.fmt is not None
        )
        profiles.append(
            ColumnProfile(
                index=idx,
                name=name,
                values=values,
                classified=classified,
                non_empty=non_empty,
                type_counts=counts,
                inferred_type=inferred,
                dominant_ratio=ratio,
                format_counts=fmt_counts,
            )
        )
    return profiles
