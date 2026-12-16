(function () {
  const KEY = "qdb-lite-theme";
  let storedTheme = null;
  let theme = "light";
  let userChangedTheme = false;
  try {
    storedTheme = localStorage.getItem(KEY);
    theme = storedTheme || "light";
  } catch (_) {}

  function applyTheme(value, persist = false) {
    theme = value;
    document.documentElement.dataset.theme = theme;
    const themeColor = document.querySelector('meta[name="theme-color"]');
    if (themeColor) themeColor.content = theme === "dark" ? "#151b17" : "#f5f2eb";
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
      const next = theme === "dark" ? "light" : "dark";
      const mode = theme === "dark" ? "Light" : "Dark";
      const icon = theme === "dark" ? "fa-sun" : "fa-moon";
      button.innerHTML = `<i class="fa-solid ${icon}" aria-hidden="true"></i><span>${mode}</span>`;
      button.setAttribute("aria-label", `Switch to ${next} mode`);
      button.setAttribute("title", `Switch to ${next} mode`);
    });
    if (persist) {
      try {
        localStorage.setItem(KEY, theme);
      } catch (_) {}
    }
  }

  applyTheme(theme);
  document.addEventListener("DOMContentLoaded", () => {
    applyTheme(theme);
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
      button.addEventListener("click", () => {
        userChangedTheme = true;
        applyTheme(theme === "dark" ? "light" : "dark", true);
      });
    });
  });

  if (!storedTheme) {
    fetch("/config.json", { cache: "no-store" })
      .then((response) => response.ok ? response.json() : null)
      .then((config) => {
        const configuredTheme = config?.ui?.default_theme;
        if (!userChangedTheme && (configuredTheme === "light" || configuredTheme === "dark")) {
          applyTheme(configuredTheme);
        }
      })
      .catch(() => {});
  }
})();
