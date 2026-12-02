import { Link, Route, Routes } from "react-router-dom";

import { DashboardPage } from "@/pages/DashboardPage";
import { DatasetPage } from "@/pages/DatasetPage";
import { NotesPage } from "@/pages/NotesPage";
import { RulesPage } from "@/pages/RulesPage";

export function App() {
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand-mark">✓</span>
          공공데이터 정합성 검토
          <span className="brand-sub">한국철도공사 · CSV</span>
        </Link>
        <nav>
          <Link to="/">대시보드</Link>
          <Link to="/notes">메모</Link>
          <Link to="/rules">검증 규칙</Link>
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/datasets/:id" element={<DatasetPage />} />
          <Route path="/notes" element={<NotesPage />} />
          <Route path="/rules" element={<RulesPage />} />
        </Routes>
      </main>
    </div>
  );
}
