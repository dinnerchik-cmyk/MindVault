// Выбор темы сохраняется в этом браузере, в том числе до входа.
const root = document.documentElement;
const themeButton = document.querySelector(".theme");
const systemDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
root.dataset.theme = systemDark ? "dark" : "light";

try {
    root.dataset.theme = localStorage.getItem("mindvault-theme") || root.dataset.theme;
} catch {
    // Если браузер запретил хранилище, тема действует до обновления страницы.
}

themeButton.hidden = false;
themeButton.onclick = function () {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try {
        localStorage.setItem("mindvault-theme", root.dataset.theme);
    } catch {
        // Переключение доступно и без localStorage.
    }
};

const showPassword = document.querySelector(".password button");
if (showPassword) {
    showPassword.hidden = false;
    showPassword.onclick = function () {
        const password = document.querySelector("#password");
        const visible = password.type === "password";
        password.type = visible ? "text" : "password";
        showPassword.setAttribute("aria-pressed", String(visible));
    };
}
