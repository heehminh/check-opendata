import type { Issue, Severity } from "@/api/types";
import { SEVERITY_LABEL, SEVERITY_RANK } from "@/lib/labels";

/** 이슈를 셀/행/열/파일 단위로 빠르게 찾기 위한 인덱스 */
export interface IssueIndex {
  byCell: Map<string, Issue[]>;
  byRow: Map<number, Issue[]>; // 행 전체에 대한 이슈 (column_index 없음)
  byColumn: Map<number, Issue[]>; // 컬럼(헤더)에 대한 이슈 (row_index 없음)
  rowsWithIssues: Set<number>; // 셀 또는 행 이슈가 하나라도 있는 행
  fileLevel: Issue[];
}

export const cellKey = (row: number, col: number) => `${row}:${col}`;

function push<K>(map: Map<K, Issue[]>, key: K, issue: Issue) {
  const list = map.get(key);
  if (list) list.push(issue);
  else map.set(key, [issue]);
}

/** 검토해제된 이슈는 표에 표시하지 않으므로 인덱스에서 제외한다 */
export function buildIssueIndex(allIssues: Issue[]): IssueIndex {
  const issues = allIssues.filter((i) => !i.dismissed);
  const index: IssueIndex = {
    byCell: new Map(),
    byRow: new Map(),
    byColumn: new Map(),
    rowsWithIssues: new Set(),
    fileLevel: [],
  };
  for (const i of issues) {
    if (i.row_index !== null && i.column_index !== null) {
      push(index.byCell, cellKey(i.row_index, i.column_index), i);
      index.rowsWithIssues.add(i.row_index);
    } else if (i.row_index !== null) {
      push(index.byRow, i.row_index, i);
      index.rowsWithIssues.add(i.row_index);
    } else if (i.column_index !== null) {
      push(index.byColumn, i.column_index, i);
    } else {
      index.fileLevel.push(i);
    }
  }
  return index;
}

export function worstSeverity(issues: Issue[] | undefined): Severity | null {
  if (!issues?.length) return null;
  return issues.reduce<Severity>(
    (worst, i) => (SEVERITY_RANK[i.severity] < SEVERITY_RANK[worst] ? i.severity : worst),
    "info",
  );
}

/** 툴팁용 설명. 여러 건이면 '의심 사유 N건' 머리말과 함께 심각도 순으로 모두 나열 */
export function describe(issues: Issue[] | undefined): string | undefined {
  if (!issues?.length) return undefined;
  const lines = [...issues]
    .sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity])
    .map((i) => `• [${SEVERITY_LABEL[i.severity]}·${i.rule_code}] ${i.message}`);
  return issues.length > 1 ? [`의심 사유 ${issues.length}건`, ...lines].join("\n") : lines[0].slice(2);
}

/** 셀의 이슈 중 가장 심각한 것의 수정 제안값 (없으면 null) */
export function bestSuggestion(issues: Issue[] | undefined): string | null {
  const withFix = (issues ?? []).filter((i) => i.suggestion !== null && !i.dismissed);
  if (!withFix.length) return null;
  withFix.sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity]);
  return withFix[0].suggestion;
}

/**
 * 확인 없이 미리 채워도 되는 수정인지: 값의 뜻은 그대로 두고 표기만 고치는 결정적인 것만.
 * V003 앞뒤·연속 공백, S005 줄바꿈·제어문자, C002 숫자형의 천단위 쉼표 제거.
 * (C002 의 결측 표기 → 빈칸, 표기 통일·주소 오타 추정 등은 사람이 확인해야 하므로 제외)
 */
export function isAutoFix(issue: Issue): boolean {
  if (issue.suggestion === null || issue.dismissed) return false;
  if (issue.rule_code === "V003" || issue.rule_code === "S005") return true;
  return issue.rule_code === "C002" && issue.suggestion !== "";
}

/** 셀의 이슈 중 미리 채워도 되는 수정 제안값 (가장 심각한 것, 없으면 null) */
export function autoFixSuggestion(issues: Issue[] | undefined): string | null {
  return bestSuggestion((issues ?? []).filter(isAutoFix));
}

/** 한 셀에 걸리는 이슈: 셀 단위 + 그 행 전체에 대한 이슈 */
export function issuesForCell(index: IssueIndex, row: number, col: number | null): Issue[] {
  const cell = col === null ? [] : (index.byCell.get(cellKey(row, col)) ?? []);
  return [...cell, ...(index.byRow.get(row) ?? [])];
}
