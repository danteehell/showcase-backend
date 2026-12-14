function element(tag, text, className) {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    return node;
}

function action(text, variant, callback) {
    const button = element("button", text, `button ${variant}`);
    button.type = "button";
    button.addEventListener("click", callback);
    return button;
}

export function editingQueue(container, decide, confirmAnswer, saveAnswer, readAnswer, isConfirmed) {
    const fields = Array.from(container.querySelectorAll("[data-field]"));
    const common = container.querySelector("[data-common-question]");
    let renderKey;

    function renderQuestion(panel, editing, group, last, questionCount, locked) {
        const label = element("label", group.question);
        const input = document.createElement("textarea");
        const name = group.names[0];
        input.rows = 3;
        input.maxLength = 1500;
        input.dataset.answer = name;
        input.value = readAnswer(editing, name, group.question)
            ?? editing.answers[name]?.[group.index] ?? "";
        let buttonLabel = "Сохранить ответ";
        if (last) buttonLabel = questionCount > 1 ? "Отправить вопросы" : "Отправить ответ";
        const button = action(buttonLabel, "primary", () => {
            if (!input.value.trim()) {
                input.setCustomValidity("Введите ответ на вопрос.");
                input.reportValidity();
                return;
            }
            confirmAnswer(editing, group, last);
        });
        if (locked && last) button.textContent = "Готовим правки…";
        input.addEventListener("input", () => {
            input.setCustomValidity("");
            saveAnswer(editing, name, group.question, input.value);
        });
        label.append(input);
        const actions = element("div", "", "revision-actions");
        actions.append(button);
        panel.append(element("h3", group.names.length > 1 ? "Общий вопрос" : "Вопрос к полю"), label, actions);
    }

    function renderRevision(panel, name, entry) {
        const problems = document.createElement("ul");
        for (const problem of entry.problems ?? []) {
            const comment = typeof problem === "string" ? problem : problem?.comment;
            if (typeof comment !== "string" || !comment.trim()) continue;
            problems.append(element("li", comment));
        }
        if (problems.childElementCount) {
            panel.append(element("h3", "Что нужно исправить"), problems);
        }
        panel.append(
            element("h3", "Вариант редакции"),
            element("p", entry.text, "revision-text"),
        );
        const actions = document.createElement("div");
        actions.className = "revision-actions";
        actions.append(
            action("Оставить", "secondary", () => decide(name, "skipped")),
            action("Применить", "primary", () => decide(name, "applied")),
        );
        panel.append(actions);
    }

    function questionGroups(editing) {
        const groups = new Map();
        for (const field of fields) {
            const name = field.dataset.field;
            const entry = editing?.fields?.[name];
            if (entry?.status !== "questions") continue;
            entry.questions.forEach((question, index) => {
                if (!groups.has(question)) groups.set(question, {question, index, names: []});
                const names = groups.get(question).names;
                if (!names.includes(name)) names.push(name);
            });
        }
        return [...groups.values()];
    }

    function answeredQuestions(editing, confirmed) {
        const previous = (editing?.clarifications ?? []).flatMap(round => {
            const pairs = new Map();
            for (const [name, items] of Object.entries(round)) {
                for (const {question, answer} of items) {
                    const key = JSON.stringify([question, answer]);
                    if (!pairs.has(key)) pairs.set(key, {question, answer, names: []});
                    const names = pairs.get(key).names;
                    if (!names.includes(name)) names.push(name);
                }
            }
            return [...pairs.values()];
        });
        return previous.concat(confirmed.map(group => ({
            ...group, answer: readAnswer(editing, group.names[0], group.question),
        })));
    }

    return {
        render(editing, locked) {
            const entries = editing?.fields ?? {};
            const groups = questionGroups(editing);
            const confirmed = groups.filter(group => isConfirmed(editing, group.names[0], group.question));
            const pending = groups.filter(group => !confirmed.includes(group));
            const answered = editing?.can_proceed ? [] : answeredQuestions(editing, confirmed);
            const shared = pending.find(group => group.names.length > 1);
            const field = shared ? null : fields.find(({dataset: {field: name}}) =>
                entries[name]?.status === "revision" || pending.some(group => group.names[0] === name),
            );
            const name = field?.dataset.field;
            const question = shared ?? pending.find(group => group.names[0] === name);
            const last = pending.length === 1;
            const key = JSON.stringify([editing?.id, name, question, question ? [last, groups.length] : entries[name], answered, locked]);
            if (key === renderKey) return;
            renderKey = key;

            common.replaceChildren();
            common.hidden = true;
            common.classList.toggle("editing-active", Boolean(shared));
            for (const block of fields) {
                block.classList.toggle("editing-active", block === field);
                for (const panel of block.querySelectorAll("[data-questions], [data-revision]")) {
                    panel.replaceChildren();
                    panel.hidden = true;
                }
            }
            for (const {question: text, answer, names} of answered) {
                const sharedAnswer = names.length > 1;
                const panel = sharedAnswer ? common : fields.find(block => block.dataset.field === names[0])
                    ?.querySelector("[data-questions]");
                if (!panel) continue;
                const item = element("div", "", "answered-question");
                item.append(
                    element("h3", sharedAnswer ? "Общий вопрос · Ответ сохранён" : "Вопрос к полю · Ответ сохранён"),
                    element("p", text),
                    element("p", answer, "revision-text"),
                );
                panel.hidden = false;
                panel.append(item);
            }
            const panel = shared ? common : field?.querySelector(question ? "[data-questions]" : "[data-revision]");
            if (!panel) return;
            panel.hidden = false;
            if (question) renderQuestion(panel, editing, question, last, groups.length, locked);
            else renderRevision(panel, name, entries[name]);
        },
        readAnswers(editing) {
            const groups = questionGroups(editing);
            const answers = new Map(groups.map(group => [
                group.question, (readAnswer(editing, group.names[0], group.question)
                    ?? editing.answers[group.names[0]]?.[group.index] ?? "").trim(),
            ]));
            return Object.fromEntries(Object.entries(editing.fields)
                .filter(([, entry]) => entry.status === "questions")
                .map(([name, entry]) => [name, entry.questions.map(question => answers.get(question))]));
        },
        focusNext() {
            const target = container.querySelector("[data-answer], [data-revision]:not([hidden]) .button.primary");
            target?.focus();
        },
    };
}
