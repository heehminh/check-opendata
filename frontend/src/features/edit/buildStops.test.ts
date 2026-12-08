import { describe, expect, it } from "vitest";

import { makeIssue } from "@/test/makeIssue";

import { buildStops } from "./EditNavigator";

const header = ["역명", "주소"];

describe("buildStops", () => {
  it("같은 셀의 이슈를 한 곳으로 묶고 위→아래, 행 전체 먼저·왼쪽 열부터 정렬한다", () => {
    const stops = buildStops(
      [
        makeIssue({ row_index: 2, column_index: 1, severity: "warning" }),
        makeIssue({ row_index: 1, column_index: 1, severity: "info", suggestion: "a" }),
        makeIssue({ row_index: 1, column_index: 1, severity: "error" }),
        makeIssue({ row_index: 1, column_index: null, rule_code: "D001", severity: "warning" }),
        makeIssue({ row_index: 1, column_index: 0, severity: "warning" }),
      ],
      header,
      [0, 10],
      false,
    );
    expect(stops.map((s) => [s.row, s.col])).toEqual([
      [1, null],
      [1, 0],
      [1, 1],
      [2, 1],
    ]);
    const cell = stops[2];
    expect(cell.columnName).toBe("주소");
    expect(cell.issues.map((i) => i.severity)).toEqual(["error", "info"]); // 심각한 것부터
    expect(cell.suggestion).toBe("a");
    expect(stops[0].suggestion).toBeNull(); // 행 전체 항목은 값 제안 없음
  });

  it("검토해제·컬럼 단위·구간 밖 항목은 제외한다", () => {
    const stops = buildStops(
      [
        makeIssue({ row_index: 1, dismissed: true }),
        makeIssue({ row_index: null, column_index: 0 }),
        makeIssue({ row_index: 50 }),
        makeIssue({ row_index: 5 }),
      ],
      header,
      [0, 10],
      false,
    );
    expect(stops.map((s) => s.row)).toEqual([5]);
  });

  it("참고 항목은 제안이 있거나 includeInfo 일 때만 들른다", () => {
    const issues = [
      makeIssue({ row_index: 1, severity: "info", suggestion: null }),
      makeIssue({ row_index: 2, severity: "info", suggestion: "x" }),
    ];
    expect(buildStops(issues, header, [0, 10], false).map((s) => s.row)).toEqual([2]);
    expect(buildStops(issues, header, [0, 10], true).map((s) => s.row)).toEqual([1, 2]);
  });

  it("헤더보다 오른쪽 열은 번호로 이름 붙인다", () => {
    const [stop] = buildStops([makeIssue({ row_index: 0, column_index: 4 })], header, [0, 10], false);
    expect(stop.columnName).toBe("5번째 열");
  });
});
