"""일관성 규칙: 중복 행, 이상치, 범주값 표기 흔들림."""

import re
import statistics
from collections import defaultdict
from collections.abc import Iterator

from app.db.models import Severity
from app.validation.base import IssueRecord, Rule, ValidationContext
from app.validation.registry import register
from app.validation.values import ValueType

_NORMALIZE = re.compile(r"[\s\-_·.()（）\[\]]+")


@register
class DuplicateRowRule(Rule):
    code = "D001"
    title = "중복 행"
    description = (
        "값이 같은 행이 반복되는 경우를 찾습니다. 순번처럼 행 번호 역할만 하는 컬럼(1씩 증가하는 고유 정수)은 "
        "비교에서 제외합니다."
    )
    severity = Severity.WARNING
    category = "consistency"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        skip = {p.index for p in ctx.profiles if p.is_row_sequence}
        if len(skip) >= ctx.table.column_count:
            skip = set()
        skipped_names = ", ".join(f"'{ctx.table.header[i]}'" for i in sorted(skip))
        suffix = f" ({skipped_names} 제외)" if skip else ""
        first_seen: dict[tuple[str, ...], int] = {}
        for r, row in enumerate(ctx.table.rows):
            key = tuple(c.strip() for i, c in enumerate(row) if i not in skip)
            if not any(key):
                continue  # 빈 행은 S003 에서 처리
            if key in first_seen:
                # 화면의 행 번호 = 데이터 행 index + 1 (헤더 다음 첫 데이터 행이 1행)
                yield self.issue(f"{first_seen[key] + 1}행과 값이 같은 중복 행입니다{suffix}.", row=r)
            else:
                first_seen[key] = r


@register
class OutlierRule(Rule):
    code = "D002"
    title = "이상치 의심"
    description = (
        "숫자 컬럼에서 사분위범위(IQR) 기준으로 크게 벗어난 값을 찾습니다. 실제 값일 수 있어 확인용입니다. "
        "건수·인원·금액 같은 수량 컬럼은 큰 값이 정상일 수 있어 제외합니다(음수는 V007 에서 오류로 표시)."
    )
    severity = Severity.INFO
    category = "consistency"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        k = ctx.settings.outlier_iqr_k
        for p in ctx.profiles:
            if p.inferred_type != ValueType.NUMBER or p.looks_like_identifier or p.named_as_quantity:
                continue
            nums = p.numbers
            if len(nums) < ctx.settings.outlier_min_samples:
                continue
            q1, _, q3 = statistics.quantiles([n for _, n in nums], n=4)
            iqr = q3 - q1
            if iqr == 0:
                continue
            low, high = q1 - k * iqr, q3 + k * iqr
            if low < 0 <= min(n for _, n in nums):
                low = 0.0  # 음수가 하나도 없는 컬럼에 '-41 ~ 85' 같은 범위를 보여 주지 않는다
            outliers = [(r, n) for r, n in nums if n < low or n > high]
            # 벗어난 값이 많으면 원래 분포가 넓은(치우친) 데이터로 보고 건너뛴다 — 소수의 튀는 값만 잡는다
            if len(outliers) > len(nums) * ctx.settings.outlier_max_ratio:
                continue
            for r, _ in outliers:
                yield self.issue(
                        f"'{p.name}' 값이 일반 범위({_fmt(low)} ~ {_fmt(high)})를 크게 벗어납니다.",
                        row=r, col=p.index, ctx=ctx, value=p.values[r],
                    )


@register
class CategoryVariantRule(Rule):
    code = "D003"
    title = "범주값 표기 흔들림"
    description = "공백·기호·대소문자만 다른 같은 값(예: '서울역' / '서울 역')을 찾습니다."
    severity = Severity.WARNING
    category = "consistency"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for p in ctx.profiles:
            if p.inferred_type != ValueType.TEXT:
                continue
            distinct = {v.strip() for v in p.values if v.strip()}
            if not 1 < len(distinct) <= ctx.settings.category_max_distinct:
                continue
            groups: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
            for v in p.values:
                s = v.strip()
                if s:
                    groups[_NORMALIZE.sub("", s).lower()][s] += 1
            for variants in groups.values():
                if len(variants) < 2:
                    continue
                major = max(variants.items(), key=lambda kv: kv[1])[0]
                for r, v in enumerate(p.values):
                    s = v.strip()
                    if s in variants and s != major:
                        yield self.issue(f"같은 값으로 보이는 '{major}' 와 표기가 다릅니다.", row=r, col=p.index,
                                         ctx=ctx, value=v, suggestion=major)


def _fmt(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:,.2f}"
