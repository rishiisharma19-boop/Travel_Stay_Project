// Theme toggle for the journey page
(() => {

    const root = document.documentElement;
    const key = 'roamly-theme';

    // Get the saved theme, or use light mode by default
    let mode = localStorage.getItem(key) || 'light';

    root.dataset.theme = mode;

    const b = document.getElementById('journey-theme');

    if (b) {

        // Update the button text according to the current theme
        const paint = () => {
            b.textContent = root.dataset.theme === 'dark'
                ? '☀ Light mode'
                : '☾ Dark mode';
        };

        paint();

        // Switch between dark mode and light mode
        b.addEventListener('click', () => {

            root.dataset.theme =
                root.dataset.theme === 'dark' ? 'light' : 'dark';

            // Save the selected theme
            localStorage.setItem(key, root.dataset.theme);

            paint();
        });
    }

})();