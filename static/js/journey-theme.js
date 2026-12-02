// Shared dark-mode button used on the results and stay-details pages.
(function setupJourneyTheme() {
    const root = document.documentElement;
    const storageKey = "roamly-theme";
    const themeButton = document.getElementById("journey-theme");

    function saveTheme(theme) {
        root.dataset.theme = theme;

        try {
            localStorage.setItem(storageKey, theme);
        } catch (error) {
            // The page still works when browser storage is unavailable.
        }

        updateButtonText();
    }

    function updateButtonText() {
        if (!themeButton) {
            return;
        }

        const isDark = root.dataset.theme === "dark";
        themeButton.textContent = isDark ? "☀ Light mode" : "☾ Dark mode";
    }

    let savedTheme = "light";

    try {
        savedTheme = localStorage.getItem(storageKey) || "light";
    } catch (error) {
        // Use the light theme when browser storage cannot be read.
    }

    root.dataset.theme = savedTheme;
    updateButtonText();

    if (themeButton) {
        themeButton.addEventListener("click", function () {
            const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
            saveTheme(nextTheme);
        });
    }
})();
