import { describe, expect, it } from "vitest";

import type { Version } from "@/api/types";

import { listTables, sameTable } from "./tableOptions";

function version(id: number, member: string | null, over: Partial<Version> = {}): Version {
  return {
    id,
    kind: "original",
    parent_id: null,
    note: null,
    file_name: "묶음.zip",
    member_path: member,
    table_name: member ?? "묶음.csv",
    encoding: "utf-8",
    sha256: "",
    size_bytes: 1,
    row_count: 1,
    column_count: 1,
    remote_updated_at: null,
    created_at: "2026-12-09T00:00:00Z",
    latest_run: null,
    ...over,
  };
}

describe("listTables", () => {
  it("표가 하나뿐인 파일이면 고를 표가 없다", () => {
    expect(listTables({ versions: [version(1, null)], current_version_ids: [1] })).toEqual([]);
  });

  it("최신 원본의 표를 먼저, 예전 다운로드에만 있던 표는 뒤에 표시한다", () => {
    const run = { id: 1, started_at: "", finished_at: null, error_count: 2, warning_count: 1, info_count: 0 };
    const versions = [
      version(5, "b.csv", { kind: "revision" }), // 최신순
      version(4, "b.csv"),
      version(3, "a.csv", { latest_run: run }),
      version(2, "옛표.csv"),
    ];
    const tables = listTables({ versions, current_version_ids: [3, 4] });
    expect(tables.map((t) => [t.member, t.versionId])).toEqual([
      ["a.csv", 3],
      ["b.csv", 4], // 수정본이 더 최근이어도 표를 고르면 최신 원본을 연다
      ["옛표.csv", 2],
    ]);
    expect(tables[0].label).toBe("a.csv — 오류 2 · 경고 1");
    expect(tables[2].label).toContain("이전 다운로드");
  });
});

describe("sameTable", () => {
  it("수정본은 고친 원본과 같은 표로 본다", () => {
    expect(sameTable(version(1, "a.csv"), version(2, "a.csv", { kind: "revision" }))).toBe(true);
    expect(sameTable(version(1, "a.csv"), version(2, "b.csv"))).toBe(false);
  });
});
