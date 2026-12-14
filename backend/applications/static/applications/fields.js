export function applicationFields(form) {
    const elements = Array.from(form.querySelectorAll("[data-field]"));
    const controls = elements.map(field => field.querySelector("input, textarea"));
    function updateCount(control) {
        const count = form.querySelector(`#${control.name}-count`);
        count.textContent = `${[...control.value].length}/${control.maxLength}`;
    }

    return {
        read: () => Object.fromEntries(controls.map(control => [control.name, control.value])),
        write(values = {}) {
            for (const control of controls) {
                control.value = values[control.name] ?? "";
                updateCount(control);
            }
        },
        onInput(callback) {
            for (const control of controls) {
                control.addEventListener("input", () => {
                    updateCount(control);
                    this.clearError(control.name);
                    callback();
                });
            }
        },
        clearError(name) {
            const control = form.elements.namedItem(name);
            control.removeAttribute("aria-invalid");
            form.querySelector(`#${name}-error`).hidden = true;
        },
        clearErrors() {
            for (const control of controls) this.clearError(control.name);
        },
        showErrors(errors) {
            let firstInvalid;
            for (const control of controls) {
                const messages = errors[control.name];
                if (!messages?.length) continue;
                const error = form.querySelector(`#${control.name}-error`);
                error.textContent = messages.join(" ");
                error.hidden = false;
                control.setAttribute("aria-invalid", "true");
                firstInvalid ??= control;
            }
            return firstInvalid;
        },
    };
}

export function sameFields(left, right) {
    return Boolean(left && right)
        && Object.keys(left).length === Object.keys(right).length
        && Object.entries(left).every(([name, value]) => value.trim() === right[name]?.trim());
}
