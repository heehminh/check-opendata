import { useEffect, useRef } from "react";

import type { Issue } from "@/api/types";
import { Icon } from "@/components/Icon";
import { bestSuggestion } from "@/features/issues/issueIndex";
import { displayRow, formatNumber } from "@/lib/format";
import { SEVERITY_LABEL, SEVERITY_RANK } from "@/lib/labels";

/** 수정 모드에서 하나씩 들르는 곳: 의심 항목이 있는 셀(또는 행 전체) */
export interface EditStop {
  row: number;
  col: number | null; // null 이면 행 전체 이슈 (중복 행, 빈 행, 열 개수 불일치 등)
  columnName: string | null;
  issues: Issue[];
  suggestion: string | null; // 자동 수정 제안값 (없으면 사람이 판단)
}

/**
 * 의심 항목을 모아 들를 곳 목록. 오류·경고 전부와, 참고 중 고칠 값이 제안된 것.
 * includeInfo 면 참고(필수값 누락 의심, 이상치 의심 등)도 모두 포함. 검토해제한 항목은 제외.
 */
export function buildStops(
  issues: Issue[],
  header: string[],
  rowRange: [number, number],
  includeInfo: boolean,
): EditStop[] {
  const byKey = new Map<string, EditStop>();
  for (const i of issues) {
    if (i.dismissed || i.row_index === null) continue;
    if (i.row_index < rowRange[0] || i.row_index >= rowRange[1]) continue;
    if (i.severity === "info" && !includeInfo && i.suggestion === null) continue;
    const key = `${i.row_index}:${i.column_index ?? "row"}`;
    let stop = byKey.get(key);
    if (!stop) {
      stop = {
        row: i.row_index,
        col: i.column_index,
        columnName: i.column_index === null ? null : (header[i.column_index] ?? `${i.column_index + 1}번째 열`),
        issues: [],
        suggestion: null,
      };
      byKey.set(key, stop);
    }
    stop.issues.push(i);
  }
  const stops = [...byKey.values()];
  for (const s of stops) {
    s.issues.sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity]);
    s.suggestion = s.col === null ? null : bestSuggestion(s.issues);
  }
  // 위에서 아래로, 같은 행이면 행 전체 이슈 먼저 그다음 왼쪽 열부터
  return stops.sort((a, b) => a.row - b.row || (a.col ?? -1) - (b.col ?? -1));
}

interface Props {
  stops: EditStop[];
  position: number;
  onMove: (position: number) => void;
  /** 이 값이 바뀔 때만 입력 창에 포커스 (이전/다음·수정 시작). 표에서 셀을 골라 위치가 바뀐 경우엔 포커스를 옮기지 않는다 */
  focusRequest: number;
  includeInfo: boolean;
  onIncludeInfo: (value: boolean) => void;
  /** 받아 둔 구간 밖에도 의심 항목이 있으면 그 수 (큰 파일) */
  outsideCount: number;
  original: (row: number, col: number) => string;
  current: (row: number, col: number) => string;
  deleted: (row: number) => boolean;
  onSetValue: (row: number, col: number, value: string) => void;
  onToggleDelete: (row: number) => void;
}

/** 보이지 않는 문자도 보이게: 앞뒤·연속 공백은 ␣, 줄바꿈은 ↵ */
const show = (v: string) =>
  v === ""
    ? "(빈칸)"
    : v
        .replace(/\r?\n|\r/g, "↵")
        .replace(/^ +| +$| {2,}/g, (m) => "␣".repeat(m.length));

/** 수정 모드 상단: 의심 항목을 이전/다음으로 하나씩 보며 바꿀 값을 확인·입력 (Enter = 다음) */
export function EditNavigator({
  stops,
  position,
  onMove,
  focusRequest,
  includeInfo,
  onIncludeInfo,
  outsideCount,
  original,
  current,
  deleted,
  onSetValue,
  onToggleDelete,
}: Props) {
  const input = useRef<HTMLInputElement>(null);
  const stop = stops[position] as EditStop | undefined;

  // 이전/다음으로 넘어가면 입력 창에 포커스 (값 전체 선택해 바로 덮어쓸 수 있게).
  // 표에서 셀을 클릭·방향키로 옮긴 경우엔 표에 포커스를 남겨 둔다 (표 안에서 계속 이동·입력)
  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, [focusRequest]);

  if (!stops.length) {
    return (
      <div className="edit-nav">
        <p className="muted small">
          고칠 의심 항목이 없습니다{outsideCount > 0 ? ` (다른 행 구간에 ${formatNumber(outsideCount)}곳)` : ""}.
        </p>
        <InfoToggle includeInfo={includeInfo} onChange={onIncludeInfo} />
      </div>
    );
  }
  if (!stop) return null;

  const go = (delta: number) => onMove(Math.min(stops.length - 1, Math.max(0, position + delta)));
  const isCell = stop.col !== null;
  const orig = isCell ? original(stop.row, stop.col!) : "";
  const now = isCell ? current(stop.row, stop.col!) : "";
  const changed = isCell && now !== orig;
  const rowDeleted = deleted(stop.row);
  const where = `${displayRow(stop.row)}행${stop.columnName ? ` · ${stop.columnName}` : " 전체"}`;

  return (
    <div className="edit-nav" role="region" aria-label="의심 항목 하나씩 고치기">
      <div className="edit-nav-head">
        <button className="btn small" onClick={() => go(-1)} disabled={position === 0} aria-label="이전 항목">
          ◀ 이전
        </button>
        <span className="edit-nav-pos" aria-live="polite">
          <strong>{formatNumber(position + 1)}</strong> / {formatNumber(stops.length)} · {where}
        </span>
        <button
          className="btn small primary"
          onClick={() => go(1)}
          disabled={position === stops.length - 1}
          aria-label="다음 항목"
        >
          다음 ▶
        </button>
        <span className="spacer" />
        <InfoToggle includeInfo={includeInfo} onChange={onIncludeInfo} />
      </div>

      <ul className="edit-nav-issues">
        {stop.issues.map((i) => (
          <li key={i.id}>
            <span className={`dot dot-${i.severity}`} aria-hidden="true" />
            <span className="sr-only">{SEVERITY_LABEL[i.severity]}</span>
            <span className="code">{i.rule_code}</span> {i.message}
          </li>
        ))}
      </ul>

      {isCell ? (
        <div className="edit-nav-fix">
          <span className="muted small">
            원래 값 <code>{show(orig)}</code>
          </span>
          <label className="edit-nav-input">
            <span>바꿀 값</span>
            <input
              ref={input}
              className={`input ${changed ? "is-changed" : ""}`}
              value={now}
              disabled={rowDeleted}
              onChange={(e) => onSetValue(stop.row, stop.col!, e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  go(e.shiftKey ? -1 : 1);
                }
              }}
              placeholder="(빈칸)"
            />
          </label>
          {stop.suggestion !== null && now !== stop.suggestion && (
            <button className="btn small" onClick={() => onSetValue(stop.row, stop.col!, stop.suggestion!)}>
              제안 값 <code>{show(stop.suggestion)}</code> 넣기
            </button>
          )}
          {changed && (
            <button className="btn small ghost" onClick={() => onSetValue(stop.row, stop.col!, orig)}>
              <Icon name="refresh" />
              원래대로
            </button>
          )}
          <span className="muted small">
            {stop.suggestion === null
              ? "자동 제안 없음 — 직접 판단해 입력하거나 그대로 두세요."
              : now === stop.suggestion
                ? "제안 값이 들어가 있습니다."
                : ""}{" "}
            Enter 다음 · Shift+Enter 이전
          </span>
        </div>
      ) : (
        <div className="edit-nav-fix">
          <button className="btn small" onClick={() => onToggleDelete(stop.row)}>
            {rowDeleted ? "행 삭제 표시 취소" : "이 행 삭제 표시"}
          </button>
          <span className="muted small">행 전체에 대한 항목입니다. 표에서 셀을 직접 고치거나 행을 지울 수 있어요.</span>
        </div>
      )}
      {outsideCount > 0 && (
        <p className="muted small">
          다른 행 구간에도 {formatNumber(outsideCount)}곳이 있습니다. 이 구간을 저장한 뒤 구간을 바꿔 이어서 고치세요.
        </p>
      )}
    </div>
  );
}

function InfoToggle({ includeInfo, onChange }: { includeInfo: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="check small" title="필수값 누락 의심·이상치 의심 같은 참고 항목도 들르기">
      <input type="checkbox" checked={includeInfo} onChange={(e) => onChange(e.target.checked)} />
      참고 항목도 들르기
    </label>
  );
}
