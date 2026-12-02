import { useState } from "react";

import { useNoteMutations } from "@/api/hooks";
import type { Note } from "@/api/types";
import { formatDateTime } from "@/lib/format";

/** 메모 1건: 본문 + 수정/삭제. 위치 표시는 호출하는 쪽에서 (화면마다 이동 방식이 달라서) */
export function NoteBody({ note }: { note: Note }) {
  const { update, remove } = useNoteMutations();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(note.body);

  if (editing) {
    return (
      <div className="note-edit">
        <textarea className="input" rows={3} value={text} onChange={(e) => setText(e.target.value)} autoFocus />
        <div className="note-actions">
          <button
            className="btn primary"
            disabled={!text.trim() || update.isPending}
            onClick={() => update.mutate({ id: note.id, body: text }, { onSuccess: () => setEditing(false) })}
          >
            저장
          </button>
          <button
            className="btn ghost"
            onClick={() => {
              setText(note.body);
              setEditing(false);
            }}
          >
            취소
          </button>
        </div>
      </div>
    );
  }
  return (
    <div className="note-body">
      <p className="note-text">{note.body}</p>
      <div className="note-actions">
        <span className="muted small" title={note.updated_at !== note.created_at ? `수정 ${formatDateTime(note.updated_at)}` : undefined}>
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
