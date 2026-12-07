import { useState } from "react";
import { Link } from "react-router-dom";

import { useNotes } from "@/api/hooks";
import { NoteBody } from "@/features/notes/NoteItem";
import { noteHref, noteLocation } from "@/features/notes/location";
import { formatNumber } from "@/lib/format";

/** 모든 데이터셋의 메모를 한곳에서. 위치를 누르면 그 데이터셋의 해당 셀로 이동 */
export function NotesPage() {
  const [search, setSearch] = useState("");
  const [q, setQ] = useState<string | undefined>();
  const { data, error, isFetching } = useNotes(q);

  return (
    <div className="page">
      <h1 className="sr-only">메모</h1>
      <section className="card">
        <div className="card-head">
          <h2>
            메모 <span className="muted small">{data ? `${formatNumber(data.length)}건` : ""}</span>
          </h2>
          <form
            className="toolbar"
            onSubmit={(e) => {
              e.preventDefault();
              setQ(search.trim() || undefined);
            }}
          >
            <input
              className="input"
              type="search"
              aria-label="메모·데이터명·컬럼 검색"
              placeholder="메모·데이터명·컬럼 검색"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </form>
        </div>
        {error && (
          <p className="error-text" role="alert">
            {error.message}
          </p>
        )}
        <div className={`table-wrap ${isFetching ? "loading" : ""}`}>
          <table className="table">
            <thead>
              <tr>
                <th>데이터명</th>
                <th>위치</th>
                <th>메모</th>
              </tr>
            </thead>
            <tbody>
              {data?.map((n) => (
                <tr key={n.id}>
                  <td className="wrap">
                    <Link to={`/datasets/${n.dataset_id}`} target="_blank" rel="noopener">{n.dataset_title}</Link>
                  </td>
                  <td>
                    <Link to={noteHref(n)} target="_blank" rel="noopener" title="새 탭에서 이 위치 열기">
                      {noteLocation(n)}
                    </Link>
                    {n.version_id !== null && <span className="muted small"> · 버전 #{n.version_id}</span>}
                    {n.version_id === null && n.row_index !== null && <span className="muted small"> · 삭제된 버전</span>}
                    {n.cell_value !== null && (
                      <div>
                        <code className="note-value">{n.cell_value || "(빈 값)"}</code>
                      </div>
                    )}
                  </td>
                  <td className="wrap note-cell">
                    <NoteBody note={n} />
                  </td>
                </tr>
              ))}
              {data && data.length === 0 && (
                <tr>
                  <td colSpan={3} className="empty">
                    {q ? "검색 결과가 없습니다." : "아직 메모가 없습니다. 데이터 화면에서 셀을 클릭하고 메모를 남겨 보세요."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
