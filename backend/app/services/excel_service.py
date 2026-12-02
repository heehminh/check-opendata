"""엑셀 내보내기/가져오기.

내보내기: '데이터' 시트(의심 셀 배경색 + 메모) + '이슈목록' 시트
가져오기: '데이터' 시트(없으면 첫 시트)를 Table 로 읽어 수정본으로 만든다.
"""

import io
from collections import defaultdict
from collections.abc import Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from app.db.models import Issue, Severity
from app.parsing.table import Table

DATA_SHEET = "데이터"
ISSUE_SHEET = "이슈목록"
GUIDE_SHEET = "안내"

_FILL = {
    Severity.ERROR: PatternFill("solid", fgColor="F8C9C4"),
    Severity.WARNING: PatternFill("solid", fgColor="FCE8B2"),
    Severity.INFO: PatternFill("solid", fgColor="D6E4F7"),
}
_SEVERITY_ORDER = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}
_SEVERITY_LABEL = {Severity.ERROR: "오류", Severity.WARNING: "경고", Severity.INFO: "참고"}
_HEADER_FONT = Font(bold=True)
_HEADER_FILL = PatternFill("solid", fgColor="E7E9EE")
MAX_COMMENTS = 20000  # 메모가 너무 많으면 엑셀이 매우 느려진다


def export_xlsx(table: Table, issues: Iterable[Issue], dismissed: set[str] | None = None) -> bytes:
    """dismissed: 검토해제된 지문. 해당 이슈는 색칠하지 않고 이슈목록에 '검토해제'로만 표시한다."""
    issues = list(issues)
    dismissed = dismissed or set()
    cell_issues: dict[tuple[int, int], list[Issue]] = defaultdict(list)
    row_issues: dict[int, list[Issue]] = defaultdict(list)
    col_issues: dict[int, list[Issue]] = defaultdict(list)
    for i in issues:
        if i.fingerprint in dismissed:
            continue
        if i.row_index is not None and i.column_index is not None:
            cell_issues[(i.row_index, i.column_index)].append(i)
        elif i.row_index is not None:
            row_issues[i.row_index].append(i)
        elif i.column_index is not None:
            col_issues[i.column_index].append(i)

    wb = Workbook(write_only=True)
    ws = wb.create_sheet(DATA_SHEET)
    comments_left = MAX_COMMENTS

    def styled(value: str, found: list[Issue]) -> WriteOnlyCell:
        nonlocal comments_left
        cell = WriteOnlyCell(ws, value=value)
        if found:
            worst = min((Severity(i.severity) for i in found), key=_SEVERITY_ORDER.__getitem__)
            cell.fill = _FILL[worst]
            if comments_left > 0:
                lines = [f"[{_SEVERITY_LABEL[Severity(i.severity)]}·{i.rule_code}] {i.message}" for i in found]
                text = "\n".join([f"의심 사유 {len(found)}건", *lines] if len(found) > 1 else lines)
                cell.comment = Comment(text[:1000], "정합성 검토")
                comments_left -= 1
        return cell

    header_cells = []
    for c, name in enumerate(table.header):
        cell = styled(name, col_issues.get(c, []))
        cell.font = _HEADER_FONT
        if not col_issues.get(c):
            cell.fill = _HEADER_FILL
        header_cells.append(cell)
    ws.append(header_cells)

    width = max([table.column_count, *(len(r) for r in table.rows)])
    for r, row in enumerate(table.rows):
        whole_row = row_issues.get(r, [])
        cells = []
        for c in range(width):
            value = row[c] if c < len(row) else ""
            cells.append(styled(value, cell_issues.get((r, c), []) + whole_row))
        ws.append(cells)

    _write_issue_sheet(wb.create_sheet(ISSUE_SHEET), issues, dismissed)
    _write_guide_sheet(wb.create_sheet(GUIDE_SHEET))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _write_issue_sheet(ws: Worksheet, issues: list[Issue], dismissed: set[str]) -> None:
    # '행'은 대시보드 화면과 같은 번호(첫 데이터 행이 1행), '엑셀 행'은 이 파일에서의 행 번호(헤더가 1행)
    ws.append(["상태", "심각도", "규칙", "행", "엑셀 행", "컬럼", "값", "내용"])
    ordered = sorted(issues, key=lambda i: (i.fingerprint in dismissed, _SEVERITY_ORDER[Severity(i.severity)],
                                            i.row_index or -1))
    for i in ordered:
        row = i.row_index + 1 if i.row_index is not None else ""
        excel_row = i.row_index + 2 if i.row_index is not None else ""
        status = "검토해제" if i.fingerprint in dismissed else "확인필요"
        ws.append([status, _SEVERITY_LABEL[Severity(i.severity)], i.rule_code, row, excel_row, i.column_name or "",
                   i.value or "", i.message])


def _write_guide_sheet(ws: Worksheet) -> None:
    lines = [
        "정합성 검토 결과 파일 사용 방법",
        "",
        "1. '데이터' 시트에서 색칠된 셀을 확인하세요. (빨강: 오류, 노랑: 경고, 파랑: 참고)",
        "2. 셀에 마우스를 올리면 의심 사유(메모)를 볼 수 있습니다. 담당자가 '검토해제'한 항목은 색칠하지 않습니다.",
        "3. '데이터' 시트에서 값을 고친 뒤 저장하고, 대시보드의 '엑셀 업로드'로 올리면 수정본으로 재검증됩니다.",
        "4. 행/열을 추가·삭제해도 됩니다. 단 첫 행은 헤더(컬럼명)로 사용됩니다.",
        "5. '이슈목록', '안내' 시트는 업로드 시 무시됩니다.",
        "6. 행 번호: 대시보드 화면과 이슈 내용의 'N행'은 첫 데이터 행을 1행으로 셉니다. "
        "이 파일에서는 헤더가 1행이라 엑셀 행 번호는 하나 더 큽니다('이슈목록' 시트의 '엑셀 행' 참고).",
    ]
    for line in lines:
        ws.append([line])


def import_xlsx(data: bytes, encoding: str = "utf-8", delimiter: str = ",") -> Table:
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb[DATA_SHEET] if DATA_SHEET in wb.sheetnames else wb.worksheets[0]
    rows = [[_cell_to_str(v) for v in row] for row in ws.iter_rows(values_only=True)]
    wb.close()
    # 엑셀은 오른쪽/아래쪽의 빈 칸을 포함할 수 있으므로 정리
    while rows and not any(v.strip() for v in rows[-1]):
        rows.pop()
    if not rows:
        return Table(header=[], rows=[], encoding=encoding, delimiter=delimiter)
    header = rows[0]
    while header and not header[-1].strip():
        header.pop()
    n = len(header)
    body = []
    for row in rows[1:]:
        extra = row[n:]
        body.append(row[:n] if not any(v.strip() for v in extra) else _rstrip_empty(row))
    return Table(header=header, rows=body, encoding=encoding, delimiter=delimiter)


def _rstrip_empty(row: list[str]) -> list[str]:
    out = list(row)
    while out and not out[-1].strip():
        out.pop()
    return out


def _cell_to_str(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if hasattr(value, "isoformat"):
        text = value.isoformat(sep=" ") if hasattr(value, "hour") else value.isoformat()  # type: ignore[call-arg]
        return text.removesuffix(" 00:00:00")
    return str(value)
