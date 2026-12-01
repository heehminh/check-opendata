"""메타 규칙: 포털에 게시된 메타데이터와 실제 파일 비교."""

from collections.abc import Iterator

from app.db.models import Severity
from app.validation.base import IssueRecord, Rule, ValidationContext
from app.validation.registry import register


@register
class RowCountMetaRule(Rule):
    code = "M001"
    title = "행 수 불일치"
    description = "포털 상세 페이지의 '전체 행' 값과 실제 파일의 데이터 행 수를 비교합니다."
    severity = Severity.WARNING
    category = "meta"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        raw = str(ctx.portal_meta.get("전체 행") or "").replace(",", "").strip()
        if not raw.isdigit():
            return
        expected, actual = int(raw), ctx.table.row_count
        if expected != actual:
            yield self.issue(f"포털에 표기된 전체 행({expected:,})과 실제 데이터 행 수({actual:,})가 다릅니다.",
                             value=str(actual))
