export function intakeForm(form, onChange) {
    const sections = Array.from(form.querySelectorAll("[data-intake-section]"));
    const rows = form.querySelector("#partner-rows");
    const template = form.querySelector("#partner-template");
    const addPartner = form.querySelector("#add-partner");
    const candidate = form.querySelector("#candidate-fields");
    const mode = form.elements["leader-mode"];
    const supportDetails = form.elements["support-details"];
    const supportCount = form.querySelector("[data-intake-count]");
    const seats = form.elements["team-seats"];
    const quotaInputs = Array.from(form.querySelectorAll("[data-quota]"));

    function readSection(container, prefix) {
        const result = {};
        for (const input of container.querySelectorAll("input, select, textarea")) {
            if (!input.name.startsWith(prefix)) continue;
            const key = input.name.slice(prefix.length);
            if (key === "kinds") {
                (result[key] ??= []);
                if (input.checked) result[key].push(input.value);
            } else {
                result[key] = input.type === "checkbox" ? input.checked : input.value;
            }
        }
        return result;
    }

    function writeSection(container, prefix, data = {}) {
        for (const input of container.querySelectorAll("input, select, textarea")) {
            if (!input.name.startsWith(prefix)) continue;
            const key = input.name.slice(prefix.length);
            if (input.name === "applicant-name" && input.readOnly) {
                input.value = input.defaultValue;
                continue;
            }
            const value = data[key];
            if (input.type === "checkbox") {
                input.checked = key === "kinds" ? (value ?? []).includes(input.value) : Boolean(value);
            } else {
                input.value = value ?? input.defaultValue ?? "";
            }
        }
    }

    function fillPartners(partners) {
        rows.replaceChildren();
        for (const [index, partner] of partners.entries()) {
            rows.insertAdjacentHTML("beforeend", template.innerHTML.replaceAll("__index__", index));
            const row = rows.lastElementChild;
            row.querySelector("[data-partner-label]").textContent = `Запись ${index + 1}`;
            writeSection(row, `partner-${index}-`, partner);
        }
        addPartner.disabled = partners.length >= 100;
    }

    function readPartners() {
        return Array.from(rows.children, (row, index) => readSection(row, `partner-${index}-`));
    }

    function read() {
        return {
            ...Object.fromEntries(sections.filter(section => section.dataset.intakeSection !== "partners").map(section => {
                const key = section.dataset.intakeSection;
                return [key, readSection(section, `${key}-`)];
            })),
            partners: readPartners(),
            quotas: Object.fromEntries(quotaInputs.filter(input => input.value).map(input => [input.dataset.quota, input.value])),
        };
    }

    function write(data = {}) {
        for (const section of sections) {
            const key = section.dataset.intakeSection;
            if (key !== "partners") writeSection(section, `${key}-`, data[key]);
        }
        mode.value = data.leader?.mode ?? "";
        seats.value = data.team?.seats ?? "25";
        fillPartners(data.partners ?? []);
        for (const input of quotaInputs) input.value = data.quotas?.[input.dataset.quota] ?? "";
        const legacy = form.querySelector("#legacy-quotas");
        for (const input of legacy.querySelectorAll("[data-quota]")) {
            input.closest(".profile-option").hidden = !Number(input.value);
        }
        legacy.hidden = !legacy.querySelector(".profile-option:not([hidden])");
        update();
    }

    function update() {
        supportCount.textContent = `${[...supportDetails.value].length}/${supportDetails.maxLength}`;
        candidate.hidden = mode.value !== "candidate";
        for (const input of candidate.querySelectorAll("input")) input.disabled = candidate.hidden;
        const allocated = quotaInputs.reduce((sum, input) => sum + (Number(input.value) || 0), 0);
        const remaining = Number(seats.value) - allocated;
        form.querySelector("#quota-counts").textContent = remaining >= 0
            ? `Распределено: ${allocated}. Осталось мест: ${remaining}.`
            : `Распределено: ${allocated}. Сверх числа мест: ${-remaining}.`;
    }

    function changed() {
        update();
        onChange(read());
    }

    for (const section of sections) {
        section.addEventListener("input", event => {
            if (event.target.name?.startsWith(`${section.dataset.intakeSection}-`) || event.target.matches("[data-quota], .partner-row input, .partner-row select")) changed();
        });
    }
    addPartner.addEventListener("click", () => {
        const partners = readPartners();
        if (partners.length >= 100) return;
        fillPartners([...partners, {}]);
        rows.lastElementChild.querySelector("input").focus();
        changed();
    });
    rows.addEventListener("click", event => {
        const row = event.target.closest("[data-remove-partner]")?.closest(".partner-row");
        if (!row) return;
        fillPartners(readPartners().filter((_, index) => rows.children[index] !== row));
        addPartner.focus();
        changed();
    });

    return {
        read,
        write,
        setLocked(locked) {
            for (const section of sections) section.disabled = locked;
        },
        clearErrors() {
            for (const control of form.querySelectorAll("[data-intake-section] [aria-invalid]")) {
                control.removeAttribute("aria-invalid");
            }
        },
        showErrors(errors) {
            for (const key of Object.keys(errors)) {
                const control = form.elements.namedItem(key);
                if (control instanceof HTMLElement && control.closest("[data-intake-section]")) {
                    control.setAttribute("aria-invalid", "true");
                }
            }
        },
    };
}
