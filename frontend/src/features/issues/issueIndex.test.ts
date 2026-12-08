import { describe, expect, it } from "vitest";

import { makeIssue } from "@/test/makeIssue";

import { autoFixSuggestion, bestSuggestion, isAutoFix } from "./issueIndex";

describe("bestSuggestion", () => {
  it("가장 심각한 이슈의 제안값을 고른다", () => {
    const got = bestSuggestion([
      makeIssue({ severity: "info", suggestion: "참고" }),
      makeIssue({ severity: "error", suggestion: "오류" }),
      makeIssue({ severity: "warning", suggestion: "경고" }),
    ]);
    expect(got).toBe("오류");
  });

  it("검토해제했거나 제안이 없는 이슈는 무시한다", () => {
    expect(bestSuggestion([makeIssue({ severity: "error", suggestion: "x", dismissed: true })])).toBeNull();
    expect(bestSuggestion([makeIssue({ suggestion: null })])).toBeNull();
    expect(bestSuggestion(undefined)).toBeNull();
  });

  it("빈 문자열(비우기)도 제안값이다", () => {
    expect(bestSuggestion([makeIssue({ rule_code: "V006", suggestion: "" })])).toBe("");
  });
});

describe("isAutoFix / autoFixSuggestion", () => {
  it("공백·줄바꿈·제어문자·천단위 쉼표만 미리 채운다", () => {
    expect(isAutoFix(makeIssue({ rule_code: "V003", suggestion: "x" }))).toBe(true);
    expect(isAutoFix(makeIssue({ rule_code: "S005", suggestion: "a b" }))).toBe(true);
    expect(isAutoFix(makeIssue({ rule_code: "C002", suggestion: "1234" }))).toBe(true);
  });

  it("판단이 필요한 제안은 미리 채우지 않는다", () => {
    expect(isAutoFix(makeIssue({ rule_code: "C002", suggestion: "" }))).toBe(false); // 결측 표기 → 빈칸
    for (const code of ["D003", "V004", "V005", "V006", "A001"]) {
      expect(isAutoFix(makeIssue({ rule_code: code, suggestion: "y" }))).toBe(false);
    }
    expect(isAutoFix(makeIssue({ rule_code: "V003", suggestion: "x", dismissed: true }))).toBe(false);
  });

  it("더 심각한 판단형 제안이 있어도 확실한 수정의 값을 쓴다", () => {
    const got = autoFixSuggestion([
      makeIssue({ rule_code: "D003", severity: "error", suggestion: "대표값" }),
      makeIssue({ rule_code: "V003", severity: "info", suggestion: "공백 정리" }),
    ]);
    expect(got).toBe("공백 정리");
  });
});
