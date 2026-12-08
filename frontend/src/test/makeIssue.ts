import type { Issue } from "@/api/types";

let nextId = 1;

/** 테스트용 이슈. 필요한 필드만 덮어쓴다 */
export function makeIssue(over: Partial<Issue> = {}): Issue {
  return {
    id: nextId++,
    rule_code: "V003",
    severity: "warning",
    row_index: 0,
    column_index: 0,
    column_name: "a",
    value: " x ",
    message: "",
    suggestion: null,
    dismissed: false,
    dismissal_reason: null,
    ...over,
  };
}
