import { useRules } from "@/api/hooks";
import { SeverityBadge } from "@/components/Badges";

const CATEGORY_LABEL: Record<string, string> = {
  structure: "구조",
  value: "값",
  consistency: "일관성",
  meta: "메타데이터",
};

export function RulesPage() {
  const { data } = useRules();
  return (
    <div className="page">
      <h1 className="sr-only">검증 규칙</h1>
      <section className="card">
        <div className="card-head">
          <h2>검증 규칙</h2>
          <span className="muted small">규칙마다 기본 심각도가 있으며, 상황에 따라 낮거나 높게 표시될 수 있습니다.</span>
        </div>
        <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>코드</th>
              <th>분류</th>
              <th>규칙</th>
              <th>기본 심각도</th>
              <th>설명</th>
            </tr>
          </thead>
          <tbody>
            {data?.map((r) => (
              <tr key={r.code}>
                <td>
                  <code>{r.code}</code>
                </td>
                <td>{CATEGORY_LABEL[r.category] ?? r.category}</td>
                <td>{r.title}</td>
                <td>
                  <SeverityBadge severity={r.severity} />
                </td>
                <td className="wrap">{r.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </section>
    </div>
  );
}
