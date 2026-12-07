import { lazy, Suspense } from "react";
import { Link, Route, Routes } from "react-router-dom";

import { Icon } from "@/components/Icon";
import { ListLink } from "@/components/ListLink";
import { useTheme } from "@/lib/theme";
import { DashboardPage } from "@/pages/DashboardPage";
import { NotesPage } from "@/pages/NotesPage";
import { RulesPage } from "@/pages/RulesPage";

// 표(AG Grid)가 들어 있는 상세 화면은 열 때 받는다. 대시보드가 표 라이브러리 때문에 무거워지지 않도록
const DatasetPage = lazy(() => import("@/pages/DatasetPage").then((m) => ({ default: m.DatasetPage })));

export function App() {
  const { theme, toggle } = useTheme();
  const toggleLabel = theme === "dark" ? "라이트 모드로 전환" : "다크 모드로 전환";
  return (
    <div className="app">
      <a className="skip-link" href="#main">
        본문 바로가기
      </a>
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand-mark">
            <Icon name="check" />
          </span>
          공공데이터 정합성 검토
          <span className="brand-sub">한국철도공사 · CSV</span>
        </Link>
        <nav aria-label="주 메뉴">
          <ListLink>대시보드</ListLink>
          <Link to="/notes">메모</Link>
          <Link to="/rules">검증 규칙</Link>
          <button className="theme-toggle" onClick={toggle} title={toggleLabel} aria-label={toggleLabel}>
            <Icon name={theme === "dark" ? "sun" : "moon"} />
            {theme === "dark" ? "라이트" : "다크"}
          </button>
        </nav>
      </header>
      <main id="main" tabIndex={-1}>
        <Suspense
          fallback={
            <div className="page">
              <p className="muted" role="status">
                불러오는 중…
              </p>
            </div>
          }
        >
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/datasets/:id" element={<DatasetPage />} />
            <Route path="/notes" element={<NotesPage />} />
            <Route path="/rules" element={<RulesPage />} />
          </Routes>
        </Suspense>
      </main>
    </div>
  );
}
