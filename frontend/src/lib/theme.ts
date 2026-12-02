/**
 * 라이트/다크 테마. <html data-theme> 로 적용하고, 사용자가 고른 값은 localStorage 에 둔다.
 * 고른 적이 없으면 OS 설정을 따른다. 첫 화면 깜빡임을 막는 초기 적용은 index.html 스크립트가 한다.
 */
import { useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "theme";
const media = () => window.matchMedia("(prefers-color-scheme: dark)");

function saved(): Theme | null {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}

const current = (): Theme => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");
const apply = (t: Theme) => {
  document.documentElement.dataset.theme = t;
};

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(current);

  // 직접 고른 적이 없으면 OS 설정 변경을 따라감
  useEffect(() => {
    const m = media();
    const onChange = () => {
      if (saved()) return;
      const t: Theme = m.matches ? "dark" : "light";
      apply(t);
      setTheme(t);
    };
    m.addEventListener("change", onChange);
    return () => m.removeEventListener("change", onChange);
  }, []);

  const toggle = () => {
    const t: Theme = theme === "dark" ? "light" : "dark";
    apply(t);
    setTheme(t);
    try {
      localStorage.setItem(KEY, t);
    } catch {
      /* 저장 못 해도 이번 화면에는 적용됨 */
    }
  };
  return { theme, toggle };
}
