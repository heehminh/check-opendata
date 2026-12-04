"""검증 엔진: 등록된 모든 규칙을 실행하고 결과를 모은다. DB 와 무관한 순수 로직."""

import logging
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.db.models import Severity
from app.parsing.table import Table
from app.validation.base import IssueRecord, Rule, ValidationContext
from app.validation.registry import all_rules

log = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    issues: list[IssueRecord]
    summary: dict[str, Any] = field(default_factory=dict)

    def count(self, severity: Severity) -> int:
        return sum(1 for i in self.issues if i.severity == severity)


def validate(table: Table, settings: Settings, portal_meta: dict[str, Any] | None = None,
             rules: list[Rule] | None = None) -> ValidationResult:
    ctx = ValidationContext(table=table, settings=settings, portal_meta=portal_meta or {})
    rules = rules if rules is not None else all_rules()
    issues: list[IssueRecord] = []
    truncated: dict[str, int] = {}
    rule_errors: dict[str, str] = {}

    for rule in rules:
        try:
            produced = 0
            for issue in rule.check(ctx):
                produced += 1
                if produced <= settings.max_issues_per_rule:
                    issues.append(issue)
            if produced > settings.max_issues_per_rule:
                truncated[rule.code] = produced
        except Exception as exc:  # 규칙 하나의 버그가 전체 검증을 멈추지 않도록
            log.exception("규칙 %s 실행 실패", rule.code)
            rule_errors[rule.code] = str(exc)

    by_rule = Counter(i.rule_code for i in issues)
    summary = {
        "by_rule": dict(by_rule),
        "truncated": truncated,
        "rule_errors": rule_errors,
        "spec_fixes": ctx.spec_fixes,  # 컬럼 정의·표기 형식 수정 제안 (C002~C004)
        "columns": [
            {"index": p.index, "name": p.name, "type": p.inferred_type.value,
             "fill_ratio": round(p.fill_ratio, 4), "dominant_ratio": round(p.dominant_ratio, 4)}
            for p in ctx.profiles
        ],
    }
    return ValidationResult(issues=issues, summary=summary)


def rule_catalog() -> list[dict[str, str]]:
    return [
        {"code": r.code, "title": r.title, "description": r.description,
         "severity": r.severity.value, "category": r.category}
        for r in all_rules()
    ]
