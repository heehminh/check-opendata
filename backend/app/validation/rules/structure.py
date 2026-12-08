"""구조 규칙: 헤더, 열 개수, 빈 행, 인코딩, 제어문자."""

import re
from collections import Counter
from collections.abc import Iterator

from app.db.models import Severity
from app.validation.base import IssueRecord, Rule, ValidationContext
from app.validation.registry import register

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@register
class EmptyFileRule(Rule):
    code = "S000"
    title = "빈 파일"
    description = "헤더가 없거나 데이터 행이 하나도 없습니다."
    severity = Severity.ERROR
    category = "structure"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        if not ctx.table.header:
            yield self.issue("파일에 헤더가 없습니다 (빈 파일).")
        elif not ctx.table.rows:
            yield self.issue("헤더만 있고 데이터 행이 없습니다.")


@register
class HeaderRule(Rule):
    code = "S001"
    title = "헤더 이상"
    description = "빈 컬럼명, 중복 컬럼명, 앞뒤 공백이 있는 컬럼명을 찾습니다."
    severity = Severity.ERROR
    category = "structure"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        names = [h.strip() for h in ctx.table.header]
        dup = {n for n, c in Counter(names).items() if c > 1 and n}
        for i, raw in enumerate(ctx.table.header):
            name = raw.strip()
            if not name:
                yield self.issue(f"{i + 1}번째 컬럼명이 비어 있습니다.", col=i, ctx=ctx, value=raw)
            elif name in dup:
                yield self.issue(f"컬럼명 '{name}' 이(가) 중복됩니다.", col=i, ctx=ctx, value=raw)
            elif raw != name:
                yield self.issue(f"컬럼명 '{name}' 앞뒤에 공백이 있습니다.", col=i, ctx=ctx, value=raw,
                                 severity=Severity.WARNING)


@register
class ColumnCountRule(Rule):
    code = "S002"
    title = "열 개수 불일치"
    description = "헤더와 열 개수가 다른 행(구분자/따옴표 오류 의심)을 찾습니다."
    severity = Severity.ERROR
    category = "structure"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        n = ctx.table.column_count
        for r, row in enumerate(ctx.table.rows):
            if len(row) == n:
                continue
            # 뒤쪽 빈 칸만 넘치는 경우(쉼표만 남은 경우)는 경고로 낮춘다
            if len(row) > n and not any(c.strip() for c in row[n:]):
                yield self.issue(f"행 끝에 빈 열이 {len(row) - n}개 더 있습니다 (헤더 {n}열, 이 행 {len(row)}열).",
                                 row=r, severity=Severity.WARNING)
            else:
                yield self.issue(f"열 개수가 헤더와 다릅니다 (헤더 {n}열, 이 행 {len(row)}열).", row=r,
                                 value=ctx.table.delimiter.join(row))


@register
class BlankRowRule(Rule):
    code = "S003"
    title = "빈 행"
    description = "모든 값이 비어 있는 행을 찾습니다."
    severity = Severity.WARNING
    category = "structure"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for r, row in enumerate(ctx.table.rows):
            if not any(c.strip() for c in row):
                yield self.issue("모든 값이 비어 있는 행입니다.", row=r)


@register
class EncodingRule(Rule):
    code = "S004"
    title = "인코딩 깨짐"
    description = "디코딩할 수 없는 바이트나 대체문자(�)가 포함된 값을 찾습니다."
    severity = Severity.ERROR
    category = "structure"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        if ctx.table.decode_errors:
            yield self.issue(
                f"파일을 {ctx.table.encoding} 로 완전히 해석하지 못했습니다. 인코딩이 섞여 있을 수 있습니다."
            )
        for c, name in enumerate(ctx.table.header):
            if "�" in name:
                yield self.issue("컬럼명에 깨진 문자가 있습니다.", col=c, ctx=ctx, value=name)
        for r, row in enumerate(ctx.table.rows):
            for c, v in enumerate(row):
                if "�" in v:
                    yield self.issue("깨진 문자(�)가 포함되어 있습니다.", row=r, col=c, ctx=ctx, value=v)


@register
class ControlCharRule(Rule):
    code = "S005"
    title = "제어문자/줄바꿈"
    description = (
        "셀 안의 제어문자 또는 줄바꿈(다른 시스템에서 행이 깨질 수 있음)을 찾습니다. 둘 다 있으면 각각 표시합니다."
    )
    severity = Severity.WARNING
    category = "structure"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for r, row in enumerate(ctx.table.rows):
            for c, v in enumerate(row):
                # 두 문제가 다 있어도 각각의 제안은 둘 다 고친 값 (제어문자 제거, 줄바꿈 → 공백)
                fixed = re.sub(r"\s*[\r\n]+\s*", " ", _CONTROL_CHARS.sub("", v)).strip()
                if _CONTROL_CHARS.search(v):
                    yield self.issue("보이지 않는 제어문자가 포함되어 있습니다.", row=r, col=c, ctx=ctx,
                                     value=repr(v), severity=Severity.ERROR, suggestion=fixed)
                if "\n" in v or "\r" in v:
                    yield self.issue("셀 안에 줄바꿈이 있습니다.", row=r, col=c, ctx=ctx, value=v, variant="newline",
                                     suggestion=fixed)
