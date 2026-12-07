import { useState } from "react";

import { useDatasetNotes, useNoteMutations } from "@/api/hooks";
import type { Note, NoteLocation } from "@/api/types";
import { displayRow } from "@/lib/format";

import { noteLocation } from "./location";
import { type LocationChoices, NoteBody } from "./NoteItem";

/** 그리드에서 클릭한 위치. col 이 null 이면 행 전체 */
export interface NoteTarget {
  row: number;
  col: number | null;
  columnName: string | null;
  value: string | null;
}

interface Props {
  datasetId: number;
  versionId: number;
  target: NoteTarget | null;
  onClearTarget: () => void;
  /** 메모 위치로 이동 (같은 버전이면 셀로 스크롤, 다른 버전이면 버전 전환) */
  onGo: (note: Note) => void;
}

export function NotesCard({ datasetId, versionId, target, onClearTarget, onGo }: Props) {
  const { data: notes } = useDatasetNotes(datasetId);
  const { create } = useNoteMutations(datasetId);
  const [text, setText] = useState("");

  const selected: NoteLocation | null = target && {
    version_id: versionId,
    row_index: target.row,
    column_index: target.col,
    column_name: target.columnName,
    cell_value: target.value,
  };
  const file: NoteLocation = { version_id: versionId, row_index: null, column_index: null, column_name: null, cell_value: null };
  const choices: LocationChoices = { selected, file };

  const submit = () => {
    if (!text.trim()) return;
    create.mutate(
      { body: text, ...(selected ?? file) },
      { onSuccess: () => setText("") },
    );
  };

  return (
    <div className="notes-panel">
      <div className="note-form">
        <span className="muted small">표에서 셀이나 행 번호를 클릭하면 그 위치에 메모를 남깁니다.</span>
        <div className="note-target">
          <span className="muted small">위치</span>
          {target ? (
            <>
              <strong>
                {displayRow(target.row)}행{target.col !== null && ` · ${target.columnName ?? `${target.col + 1}번째 열`}`}
              </strong>
              {target.value !== null && <code className="note-value">{target.value || "(빈 값)"}</code>}
              <button className="btn ghost small" onClick={onClearTarget}>
                파일 전체로
              </button>
            </>
          ) : (
            <strong>파일 전체</strong>
          )}
        </div>
        <textarea
          className="input"
          rows={3}
          aria-label="메모 내용"
          placeholder="이상하다고 생각한 점, 확인할 내용 등을 적어 두세요"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit();
          }}
        />
        <div className="note-actions">
          <span className="muted small">Ctrl+Enter 로 저장</span>
          <button className="btn primary" disabled={!text.trim() || create.isPending} onClick={submit}>
            {create.isPending ? "저장 중…" : "메모 남기기"}
          </button>
        </div>
        {create.error && (
          <p className="error-text small" role="alert">
            {create.error.message}
          </p>
        )}
      </div>
      {notes && notes.length === 0 && <p className="empty">아직 메모가 없습니다.</p>}
      {notes && notes.length > 0 && (
        <ul className="note-list">
          {notes.map((n) => (
            <li key={n.id}>
              <button className="note-loc" onClick={() => onGo(n)} title="이 위치로 이동">
                {noteLocation(n)}
                {n.version_id !== null && n.version_id !== versionId && <span className="muted"> · 버전 #{n.version_id}</span>}
                {n.version_id === null && n.row_index !== null && <span className="muted"> · 삭제된 버전</span>}
                {n.cell_value !== null && <code className="note-value">{n.cell_value || "(빈 값)"}</code>}
              </button>
              <NoteBody note={n} choices={choices} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
