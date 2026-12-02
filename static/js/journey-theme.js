/* Roamly theme control for the results and stay detail pages. */

(() => {
    "use strict";

    const pageRoot = document.documentElement;
    const storageKey = "roamly-theme";
    const themeButton = document.getElementById("journey-theme");

    // Use the visitor's saved theme. Light mode is the default.
    const savedTheme = localStorage.getItem(storageKey) || "light";
    pageRoot.dataset.theme = savedTheme;

    if (!themeButton) {
        return;
    }

    function updateButtonText() {
        const isDarkMode = pageRoot.dataset.theme === "dark";
        themeButton.textContent = isDarkMode ? "☀ Light mode" : "☾ Dark mode";
    }

    updateButtonText();

    themeButton.addEventListener("click", () => {
        const isDarkMode = pageRoot.dataset.theme === "dark";
        const nextTheme = isDarkMode ? "light" : "dark";

        pageRoot.dataset.theme = nextTheme;
        localStorage.setItem(storageKey, nextTheme);
        updateButtonText();
    });
})();
