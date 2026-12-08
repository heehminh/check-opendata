"""검증 규칙의 기반 클래스와 공용 자료구조.

새 규칙 추가 방법:
    1. app/validation/rules/ 아래 모듈에 Rule 을 상속한 클래스를 만들고
    2. @register 데코레이터를 붙인다. (rules/__init__.py 가 모듈을 자동 import)
"""

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, ClassVar

from app.core.config import Settings
from app.db.models import Severity
from app.parsing.table import Table
from app.validation.column_spec import ColumnSpecs, match_specs
from app.validation.profile import ColumnProfile, build_profiles

MAX_VALUE_LENGTH = 200


@dataclass(frozen=True)
class IssueRecord:
    rule_code: str
    severity: Severity
    message: str
    row_index: int | None = None  # 0부터 (헤더 제외)
    column_index: int | None = None
    column_name: str | None = None
    value: str | None = None
    # 같은 규칙이 한 셀에 서로 다른 문제를 여러 개 낼 때 구분하는 안정적인 키 (검토해제 지문에 포함)
    variant: str = ""
    # 자동으로 고칠 수 있는 경우 바꿀 값 (화면 편집에서 미리 채움). 사람이 판단해야 하면 None. 빈 문자열 = 비우기
    suggestion: str | None = None


@dataclass
class ValidationContext:
    table: Table
    settings: Settings
    portal_meta: dict[str, Any] = field(default_factory=dict)
    # 규칙이 제안하는 컬럼 정의·표기 형식 수정안 (검증 결과 summary['spec_fixes'] 로 저장)
    spec_fixes: list[dict[str, Any]] = field(default_factory=list)

    @cached_property
    def profiles(self) -> list[ColumnProfile]:
        return build_profiles(self.table, self.settings.type_inference_ratio)

    @cached_property
    def column_specs(self) -> ColumnSpecs:
        """포털 컬럼 정의(데이터타입·최대길이·표현방식)와 헤더의 매칭. 정의가 없으면 available=False."""
        return match_specs(self.table.header, self.portal_meta.get("columns"))


class Rule(ABC):
    code: ClassVar[str]
    title: ClassVar[str]
    description: ClassVar[str]
    severity: ClassVar[Severity]
    category: ClassVar[str]  # structure | value | consistency | meta

    @abstractmethod
    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]: ...

    def issue(
        self,
        message: str,
        *,
        row: int | None = None,
        col: int | None = None,
        ctx: ValidationContext | None = None,
        value: str | None = None,
        severity: Severity | None = None,
        variant: str = "",
        suggestion: str | None = None,
    ) -> IssueRecord:
        column_name = None
        if col is not None and ctx is not None and col < len(ctx.table.header):
            column_name = ctx.table.header[col]
        if suggestion is not None and suggestion == value:
            suggestion = None  # 바꿀 게 없으면 제안하지 않음
        if value is not None and len(value) > MAX_VALUE_LENGTH:
            value = value[:MAX_VALUE_LENGTH] + "…"
        return IssueRecord(
            rule_code=self.code,
            severity=severity or self.severity,
            message=message,
            row_index=row,
            column_index=col,
            column_name=column_name,
            value=value,
            variant=variant,
            suggestion=suggestion,
        )
