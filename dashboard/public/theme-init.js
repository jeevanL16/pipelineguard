try {
  const stored = localStorage.getItem("pg-theme");
  const preference = stored === "light" || stored === "dark" ? stored : "system";
  const systemTheme = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  const theme = preference === "system" ? systemTheme : preference;
  document.documentElement.dataset.theme = theme;
  document.documentElement.dataset.themeMode = preference;
  document.documentElement.style.colorScheme = theme;
} catch {
  document.documentElement.dataset.theme = "dark";
}

try {
  sessionStorage.removeItem("pipelineguard_access_token");
} catch {
  // Storage may be unavailable in private contexts.
}
