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
    button.onclick = function () {
        const dialog = document.getElementById(button.dataset.dialog);
        // Для каждой папки используем одно и то же окно редактирования.
        if (button.classList.contains("manage")) {
            const form = dialog.querySelector("form");
            form.action = form.dataset.route + "/" + button.dataset.id;
            form.elements.namedItem("name").value = button.dataset.name;
            form.querySelector("select").value = button.dataset.value;
            dialog.querySelector("details").open = false;
        }
        if (["move", "delete"].includes(button.dataset.dialog)) {
            document.querySelector("#more").close();
        }
        dialog.showModal();
    };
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

// Переносим только строки списка из этой вкладки, без внешнего HTML.
let draggedNote = null;
for (const entry of document.querySelectorAll('.entry[draggable="true"]')) {
    entry.ondragstart = function (event) {
        draggedNote = entry.dataset;
        event.dataTransfer.effectAllowed = "move";
    };
    entry.ondragend = () => { draggedNote = null; };
}

for (const folder of document.querySelectorAll("[data-folder]")) {
    folder.ondragover = function (event) {
        if (!draggedNote) return;
        event.preventDefault();
        folder.classList.add("drop-target");
    };
    folder.ondragleave = () => folder.classList.remove("drop-target");
    folder.ondrop = function (event) {
        event.preventDefault();
        folder.classList.remove("drop-target");
        if (!draggedNote) return;
        const form = document.querySelector("#move form");
        form.action = "/notes/" + draggedNote.note + "/move";
        form.elements.revision.value = draggedNote.revision;
        form.elements.folder.value = folder.dataset.folder;
        form.requestSubmit();
    };
}
