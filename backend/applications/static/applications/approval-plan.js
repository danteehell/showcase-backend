(() => {
    const panel = document.querySelector("#plan-decision");
    if (!panel) return;
    const approve = document.querySelector('#decision a[href="?decision=approve#decision"]');
    approve.addEventListener("click", event => {
        event.preventDefault();
        panel.hidden = false;
        approve.setAttribute("aria-current", "true");
        approve.classList.remove("text-important", "border-base-200", "dark:border-base-700", "hover:bg-base-100", "dark:hover:bg-base-800");
        approve.classList.add("bg-primary-600", "border-primary-600", "text-white");
    });

    for (const row of document.querySelectorAll("[data-plan-field]")) {
        const view = row.querySelector("[data-view]");
        const input = row.querySelector("[data-input]");
        const field = input.querySelector("input, select");
        const undo = input.querySelector("[data-undo]");
        const edit = view.querySelector("button");
        let saved = row.dataset.original;
        const option = field.options && [...field.options].find(item => item.value === saved);
        row.querySelector("[data-display]").textContent = option?.text || saved || "—";
        function toggle(editing) {
            input.hidden = !editing;
            view.hidden = editing;
        }
        toggle(row.hasAttribute("data-changed") || field.getAttribute("aria-invalid") === "true");
        function apply() {
            if (!field.reportValidity()) return;
            saved = field.value;
            row.querySelector("[data-display]").textContent = field.selectedOptions?.[0]?.text || saved || "—";
            toggle(false);
            edit.focus();
        }
        input.querySelector("[data-apply]").addEventListener("click", apply);
        field.addEventListener("keydown", event => {
            if (event.key === "Enter" && !field.options) {
                event.preventDefault();
                apply();
            }
        });
        edit.addEventListener("click", () => {
            toggle(true);
            if (field.options) django.jQuery(field).select2("open");
            else field.focus();
        });
        undo.addEventListener("click", () => {
            field.value = saved;
            if (field.options) django.jQuery(field).trigger("change.select2");
            field.dispatchEvent(new Event("input", {bubbles: true}));
            toggle(false);
            edit.focus();
        });
        field.addEventListener("invalid", () => toggle(true));
    }
})();

(() => {
    const editor = document.querySelector("#quota-editor");
    if (!editor) return;
    const groups = [...editor.querySelectorAll("details")];
    const search = editor.querySelector("input[type=search]");
    const summary = editor.querySelector("output");
    const total = document.querySelector("#id_seats");
    const any = document.querySelector("#id_any");

    function updateTotals() {
        let used = Number(any.value);
        for (const group of groups) {
            const count = [...group.querySelectorAll("input")].reduce((sum, input) => sum + Number(input.value), 0);
            group.querySelector("[data-total]").textContent = count ? " · Мест: " + count : "";
            used += count;
        }
        summary.textContent = "Указано мест: " + used + " из " + (total.value || 0);
        summary.classList.toggle("text-red-600", used !== Number(total.value));
    }

    for (const field of [editor, total, any]) field.addEventListener("input", updateTotals);
    updateTotals();

    const normalize = text => text.trim().toLowerCase().replaceAll("ё", "е");
    function filter() {
        const query = normalize(search.value);
        for (const group of groups) {
            if (!query) {
                group.hidden = false;
                if (group.dataset.open) group.open = group.dataset.open === "true";
                delete group.dataset.open;
                group.querySelectorAll("[hidden]").forEach(row => row.hidden = false);
                continue;
            }
            group.dataset.open ??= String(group.open);
            const faculty = normalize(group.querySelector("summary span").textContent).includes(query);
            for (const specialty of group.querySelectorAll("[data-specialty]")) {
                const match = faculty || normalize(specialty.querySelector("label").textContent).includes(query);
                for (const row of specialty.querySelectorAll("[data-profile]")) {
                    row.hidden = !match && !normalize(row.querySelector("label").textContent).includes(query);
                }
                specialty.hidden = !match && !specialty.querySelector("[data-profile]:not([hidden])");
            }
            group.hidden = !group.querySelector("[data-specialty]:not([hidden])");
            group.open = !group.hidden;
        }
        editor.querySelector("[data-empty]").hidden = groups.some(group => !group.hidden);
    }
    search.addEventListener("input", filter);
    editor.addEventListener("invalid", event => {
        search.value = "";
        filter();
        event.target.closest("details").open = true;
    }, true);

})();

(() => {
    // Save one match without reloading or replacing unsaved plan fields.
    const forms = [...document.querySelectorAll("form[data-match]")];
    const buttons = document.querySelectorAll("form[data-match] button, #decision form button");
    for (const form of forms) {
        const key = form.elements.operation.value;
        const errorSelector = `#decision [data-match-error="${key}"]`;
        document.querySelector(errorSelector)?.addEventListener("click", () => {
            form.closest("details").open = true;
        });
        const status = form.querySelector("[role=status]");
        const select = form.querySelector("select");
        const summary = form.querySelector("[data-summary]");
        const selector = form.querySelector("[data-selector]");
        const cancel = form.querySelector("[data-cancel]");
        const edit = form.querySelector("[data-edit]");
        let saved = summary.dataset.saved;
        function setEditing(editing) {
            summary.hidden = editing;
            selector.hidden = !editing;
            status.textContent = "";
        }
        edit.addEventListener("click", () => {
            setEditing(true);
            django.jQuery(select).select2("open");
        });
        cancel.addEventListener("click", () => {
            django.jQuery(select).val(saved).trigger("change.select2");
            setEditing(false);
            edit.focus();
        });
        django.jQuery(select).on("change", () => status.textContent = "Изменения не сохранены");
        form.addEventListener("submit", async event => {
            event.preventDefault();
            const data = new FormData(form);
            buttons.forEach(button => button.disabled = true);
            select.disabled = true;
            status.textContent = "Сохранение…";
            try {
                const response = await fetch(form.action, {
                    method: "POST", body: data, headers: {"X-Requested-With": "XMLHttpRequest"},
                });
                const {marker, created, error} = await response.json();
                if (error) {
                    status.textContent = error;
                    return;
                }
                if (!response.ok || !marker) throw new Error();
                document.querySelectorAll("input[name=marker]").forEach(input => input.value = marker);
                for (const item of document.querySelectorAll(errorSelector)) {
                    const list = item.parentElement;
                    item.remove();
                    if (!list.children.length) list.remove();
                }
                if (created) {
                    const org = select.name.startsWith("org_");
                    for (const field of document.querySelectorAll("form[data-match] select")) {
                        if (field.name.startsWith("org_") === org) {
                            field.add(new Option(created.name, created.id, false, field === select));
                        }
                    }
                    django.jQuery(select).trigger("change.select2");
                }
                saved = select.value;
                summary.querySelector("[data-value]").textContent =
                    select.selectedOptions[0].text.replace(/^Возможное совпадение · /, "");
                cancel.hidden = false;
                setEditing(false);
            } catch {
                status.textContent = "Не удалось подтвердить сохранение. Обновите карточку.";
            } finally {
                select.disabled = false;
                buttons.forEach(button => button.disabled = false);
            }
        });
    }
})();
