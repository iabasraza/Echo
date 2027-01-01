export type ThemeMode = "day" | "night";

const STORAGE_KEY = "echo.theme";

export function getInitialTheme(): ThemeMode {
  const query = new URLSearchParams(window.location.search).get("theme");
  if (query === "night" || query === "midnight" || query === "dark") {
    return "night";
  }
  if (query === "day" || query === "parchment" || query === "light") {
    return "day";
  }
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved === "night" || saved === "day") return saved;
  return "day";
}

export function applyTheme(mode: ThemeMode) {
  document.documentElement.dataset.theme = mode;
  localStorage.setItem(STORAGE_KEY, mode);
}
