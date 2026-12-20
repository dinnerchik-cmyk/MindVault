const workspace = document.querySelector(".workspace");
const editor = document.querySelector("#editor");
const statusLine = document.querySelector("#state");
let changed = false;

// После перехода оставляем открытую заметку в видимой части списка.
const current = document.querySelector(".entry.active");
if (current) current.scrollIntoView({block: "nearest"});

function toggleLibrary() {
    const wide = window.matchMedia("(min-width: 1101px)").matches;
    workspace.classList.toggle(wide ? "collapsed" : "show-menu");
}

for (const button of document.querySelectorAll(".toggle-library")) {
    button.onclick = toggleLibrary;
}

const focusButton = document.querySelector(".focus");
if (focusButton) {
    focusButton.onclick = () => workspace.classList.toggle("focused");
}

for (const button of document.querySelectorAll("[data-dialog]")) {
    button.onclick = () => document.getElementById(button.dataset.dialog).showModal();
}

for (const dialog of document.querySelectorAll("dialog")) {
    const close = document.createElement("button");
    close.className = "close tool";
    close.textContent = "×";
    close.setAttribute("aria-label", "Закрыть");
    close.onclick = () => dialog.close();
    dialog.append(close);
}

document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !document.querySelector("dialog[open]")) {
        workspace.classList.remove("show-menu", "focused");
    }
    if (!event.ctrlKey && !event.metaKey) return;
    if (event.code === "KeyK") {
        event.preventDefault();
        if (!document.querySelector("dialog[open]")) document.querySelector("#search").showModal();
    }
    if (event.code === "KeyS" && editor && !document.querySelector("dialog[open]")) {
        event.preventDefault();
        editor.requestSubmit();
    }
});

// Сохраняем через fetch, чтобы в случае ошибки текст оставался на экране.
async function saveNote(event) {
    event.preventDefault();
    const button = document.querySelector('[form="editor"]');
    if (button.disabled) return;
    button.disabled = true;
    editor.inert = true;
    statusLine.textContent = "Сохранение…";
    try {
        const response = await fetch(editor.action, {method: "POST", body: new FormData(editor)});
        const address = new URL(response.url);
        if (response.ok && response.redirected && address.searchParams.has("note")) {
            changed = false;
            location.replace(response.url);
            return;
        }

        statusLine.classList.add("error");
        if (response.status === 409) {
            statusLine.textContent = "Версия устарела. Скопируйте текст перед обновлением страницы.";
        } else if (response.status === 400 && response.headers.get("Content-Type").startsWith("text/plain")) {
            statusLine.textContent = await response.text();
        } else {
            statusLine.textContent = "Не сохранено. Скопируйте текст и проверьте вход в аккаунт.";
        }
    } catch {
        statusLine.textContent = "Нет связи с сервером. Повторите сохранение.";
    } finally {
        editor.inert = false;
        button.disabled = false;
    }
}

if (editor) {
    editor.onsubmit = saveNote;
    editor.oninput = function () {
        changed = true;
        statusLine.classList.remove("error");
        statusLine.textContent = "Есть несохранённые изменения";
    };
    window.addEventListener("beforeunload", function (event) {
        if (changed) {
            event.preventDefault();
            event.returnValue = true;
        }
    });
}
