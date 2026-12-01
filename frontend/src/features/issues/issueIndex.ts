import type { Issue, Severity } from "@/api/types";
import { SEVERITY_RANK } from "@/lib/labels";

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

export function describe(issues: Issue[] | undefined): string | undefined {
  if (!issues?.length) return undefined;
  return issues.map((i) => `[${i.rule_code}] ${i.message}`).join("\n");
}
