document.addEventListener("DOMContentLoaded", () => {
    const search = document.querySelector("#changelist-search #searchbar");
    if (!search) return;

    const mac = /Mac|iPhone|iPad/.test(navigator.platform);
    const hint = search.parentElement.querySelector("kbd span");
    if (hint) hint.textContent = mac ? "⌘/" : "Ctrl + /";
    search.setAttribute("aria-keyshortcuts", mac ? "Meta+/" : "Control+/");

    document.addEventListener("keydown", (event) => {
        // The physical slash key produces a different character in Russian.
        if (event.code !== "Slash" || !(mac ? event.metaKey : event.ctrlKey) ||
            event.shiftKey || event.altKey || event.isComposing || event.defaultPrevented) return;

        const active = document.activeElement;
        if (active.isContentEditable || active.closest("input, textarea, select, [role=dialog], dialog")) return;

        event.preventDefault();
        search.focus();
    });
});
