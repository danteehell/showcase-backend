export function profilePicker(element) {
    const search = element.querySelector("#profile-search");
    const noResults = element.querySelector("#no-profiles");
    const groups = Array.from(element.querySelectorAll("[data-faculty]"), button => {
        const list = document.getElementById(button.getAttribute("aria-controls"));
        return {
            button, list,
            specialties: [...list.querySelectorAll(".profile-specialty")],
            inputs: [...list.querySelectorAll("[data-quota]")],
            count: button.querySelector(".faculty-count"),
            name: button.querySelector(".faculty-name").textContent,
        };
    });
    const profileInputs = [...element.querySelectorAll("[data-profile-id]")];
    const quotaInputs = [...element.querySelectorAll("[data-quota]")];
    let active = groups[0];
    let recommended = new Set();

    function labelMatches(row, query) {
        return row.querySelector("label").textContent.toLocaleLowerCase("ru").includes(query);
    }

    function update() {
        const query = search.value.trim().toLocaleLowerCase("ru");
        const available = [];
        for (const group of groups) {
            const nameMatches = group.name.toLocaleLowerCase("ru").includes(query);
            group.count.hidden = !group.inputs.some(input => Number(input.value) > 0);
            for (const section of group.specialties) {
                const heading = section.querySelector(".specialty-option");
                const matches = nameMatches || labelMatches(heading, query);
                const profiles = [...section.querySelectorAll(".profile-track")];
                for (const row of profiles) row.hidden = !matches && !labelMatches(row, query);
                section.hidden = !matches && profiles.every(row => row.hidden);
            }
            group.button.hidden = group.specialties.every(section => section.hidden);
            if (!group.button.hidden) available.push(group);
        }
        if (!available.includes(active)) active = available[0];
        for (const group of groups) {
            group.button.setAttribute("aria-expanded", String(group === active));
            group.list.hidden = group !== active;
        }
        noResults.hidden = Boolean(available.length);
    }

    for (const group of groups) {
        group.button.addEventListener("click", () => {
            active = group;
            update();
        });
    }
    element.addEventListener("input", update);
    element.addEventListener("click", event => {
        const button = event.target.closest(".profile-description-toggle");
        if (!button) return;
        const description = document.getElementById(button.getAttribute("aria-controls"));
        const expanded = description.hidden;
        description.hidden = !expanded;
        button.setAttribute("aria-expanded", String(expanded));
        button.querySelector(".description-action").textContent = expanded ? "Скрыть" : "Описание";
    });

    return {
        showAllocationErrors(errors) {
            for (const input of quotaInputs) {
                const message = errors?.[input.dataset.quota];
                const id = `${input.id}-error`;
                let error = document.getElementById(id);
                if (message && !error) {
                    error = document.createElement("small");
                    error.id = id;
                    error.className = "quota-error";
                    input.after(error);
                }
                if (error) {
                    error.textContent = message ?? "";
                    error.hidden = !message;
                }
                if (message) {
                    input.setAttribute("aria-invalid", "true");
                    input.setAttribute("aria-describedby", id);
                } else if (input.getAttribute("aria-describedby") === id) {
                    input.removeAttribute("aria-invalid");
                    input.removeAttribute("aria-describedby");
                }
            }
        },
        selectedIds() {
            return profileInputs.filter(input => Number(input.value) > 0).map(input => Number(input.dataset.profileId));
        },
        recommend(ids) {
            recommended = new Set(ids);
            for (const input of profileInputs) {
                input.labels[0].querySelector(".quota-recommended").hidden = !recommended.has(Number(input.dataset.profileId));
            }
            update();
        },
        openAllocated() {
            active = groups.find(group => group.inputs.some(input => Number(input.value) > 0)) ?? active;
            update();
        },
        openRecommended() {
            search.value = "";
            active = groups.find(group => group.inputs.some(input => recommended.has(Number(input.dataset.profileId)))) ?? active;
            update();
        },
        reset() {
            search.value = "";
            active = groups[0];
            update();
        },
    };
}
