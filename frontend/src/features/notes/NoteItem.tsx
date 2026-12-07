import { useState } from "react";

import { useNoteMutations } from "@/api/hooks";
import type { Note, NoteLocation } from "@/api/types";
import { formatDateTime } from "@/lib/format";

import { noteLocation } from "./location";

/** 수정 중 위치를 바꿀 때 고를 수 있는 곳 (데이터 화면에서만. 표가 있어야 셀을 고를 수 있음) */
export interface LocationChoices {
  /** 표에서 지금 선택한 셀/행 (없으면 null) */
  selected: NoteLocation | null;
  /** 지금 보고 있는 버전의 파일 전체 */
  file: NoteLocation;
}

const sameLocation = (a: NoteLocation, b: NoteLocation) =>
  a.version_id === b.version_id && a.row_index === b.row_index && a.column_index === b.column_index;

/** 메모 1건: 본문 + 수정/삭제. 위치 표시는 호출하는 쪽에서 (화면마다 이동 방식이 달라서) */
export function NoteBody({ note, choices }: { note: Note; choices?: LocationChoices }) {
  const { update, remove } = useNoteMutations();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(note.body);
  // 수정 중 새로 고른 위치. undefined 면 그대로
  const [moveTo, setMoveTo] = useState<NoteLocation | undefined>();

  const cancel = () => {
    setText(note.body);
    setMoveTo(undefined);
    setEditing(false);
  };

  const save = () =>
    update.mutate(
      { id: note.id, body: text, location: moveTo },
      {
        onSuccess: () => {
          setMoveTo(undefined);
          setEditing(false);
        },
      },
    );

  if (editing) {
    const shown = moveTo ?? note;
    return (
      <div className="note-edit">
        <div className="note-move">
          <span>
            <span className="muted small">위치</span>
            <strong>{noteLocation(shown)}</strong>
            {shown.cell_value !== null && <code className="note-value">{shown.cell_value || "(빈 값)"}</code>}
            {moveTo && <span className="badge note-moved">변경</span>}
          </span>
          {choices ? (
            <span className="note-move-actions">
              <button
                className="btn small"
                disabled={!choices.selected || sameLocation(choices.selected, shown)}
                title={choices.selected ? undefined : "표에서 셀이나 행 번호를 먼저 클릭하세요"}
                onClick={() => choices.selected && setMoveTo(choices.selected)}
              >
                {choices.selected ? `선택한 위치로 (${noteLocation(choices.selected)})` : "표에서 위치를 클릭하세요"}
              </button>
              <button
                className="btn small"
                disabled={sameLocation(choices.file, shown)}
                onClick={() => setMoveTo(choices.file)}
              >
                파일 전체로
              </button>
              {moveTo && (
                <button className="btn ghost small" onClick={() => setMoveTo(undefined)}>
                  위치 되돌리기
                </button>
              )}
            </span>
          ) : (
            <span className="muted small">위치는 데이터 화면의 메모 탭에서 바꿀 수 있습니다.</span>
          )}
        </div>
        <textarea
          className="input"
          rows={3}
          aria-label="메모 수정"
          value={text}
          onChange={(e) => setText(e.target.value)}
          autoFocus
        />
        <div className="note-actions">
          <button className="btn primary" disabled={!text.trim() || update.isPending} onClick={save}>
            저장
          </button>
          <button className="btn ghost" onClick={cancel}>
            취소
          </button>
        </div>
        {update.error && (
          <p className="error-text small" role="alert">
            {update.error.message}
          </p>
        )}
      </div>
    );
  }
  return (
    <div className="note-body">
      <p className="note-text">{note.body}</p>
      <div className="note-actions">
        <span
          className="muted small"
          title={note.updated_at !== note.created_at ? `수정 ${formatDateTime(note.updated_at)}` : undefined}
        >
          {formatDateTime(note.created_at)}
          {note.updated_at !== note.created_at && " (수정됨)"}
        </span>
        <button className="btn ghost small" onClick={() => setEditing(true)}>
          수정
        </button>
        <button
          className="btn ghost small"
          disabled={remove.isPending}
          onClick={() => {
            if (confirm("이 메모를 삭제할까요?")) remove.mutate(note.id);
          }}
        >
          삭제
        </button>
      </div>
    </div>
  );
}
