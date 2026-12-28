import {newOperationKey, RequestError, request, runOperation} from "./api.js?v=3";
import {editingQueue} from "./editing.js?v=8";
import {applicationFields, sameFields} from "./fields.js";
import {intakeForm} from "./intake.js?v=4";
import {profilePicker} from "./profiles.js?v=4";
import {readDraft, saveDraft} from "./storage.js?v=3";

const form = document.getElementById("application-form");
const fillExample = document.getElementById("fill-example");
const editor = applicationFields(form);
const fieldsContainer = document.getElementById("application-fields");
const reviewButton = document.getElementById("review-button");
const nextStep = document.getElementById("next-step");
const descriptionStep = document.getElementById("description-step");
const directionsStep = document.getElementById("directions-step");
const directionsPreview = document.getElementById("directions-preview");
const matchButton = document.getElementById("match-button");
const draftActions = document.getElementById("draft-actions");
const submitAction = document.getElementById("submit-action");
const submitButton = document.getElementById("submit-button");
const cancelButton = document.getElementById("cancel-button");
const formError = document.getElementById("form-error");
const reviewStatus = document.getElementById("review-status");
const matchStatus = document.getElementById("match-status");
const intakeStatus = document.getElementById("intake-status");
const authorReply = document.getElementById("author-reply");
const confirmation = document.getElementById("confirmation");

let local = readDraft();
let draft = {};
let busy = "";
let ready = false;
let intakeTimer;
let intakeSave;
const intake = intakeForm(form, saveDetails);

function saveDetails(details) {
    persist({details, detailsDirty: true, pendingSubmission: null});
    clearTimeout(intakeTimer);
    intakeTimer = setTimeout(() => flushIntake().catch(() => {}), 450);
    render();
}

async function flushIntake() {
    clearTimeout(intakeTimer);
    while (intakeSave) await intakeSave;
    if (!local.detailsDirty) return;

    const details = local.details;
    intakeStatus.textContent = "Сохраняем черновик…";
    intakeSave = request(form.dataset.intakeUrl, {
        application_id: draft.application?.id ?? null,
        details,
    }).then(({data}) => {
        if (!draft.application) {
            draft.application = data.application;
            persist({applicationId: draft.application.id});
        }
        if (local.details === details) {
            draft.application.details = data.application.details;
            draft.quota_errors = data.quota_errors;
            persist({detailsDirty: false});
            intakeStatus.textContent = "Черновик сохранён.";
        }
    }).catch(error => {
        intakeStatus.textContent = error.status === 403 ? error.message : "Не удалось сохранить дополнительные сведения.";
        throw error;
    });

    try {
        await intakeSave;
    } finally {
        intakeSave = null;
        render();
    }
}

const picker = profilePicker(document.getElementById("profile-picker"));

function persist(changes) {
    local = {...local, ...changes};
    saveDraft(local);
}

const queue = editingQueue(fieldsContainer, async (field, action) => {
    await perform("decision", () => decide(field, action));
    if (formError.hidden) queue.focusNext();
}, confirmAnswer, saveAnswer, readAnswer, isAnswerConfirmed);

function answerKey(name, question) {
    return JSON.stringify([name, question]);
}

function readAnswer(editing, name, question) {
    if (local.answers?.sessionId === editing.id) {
        return local.answers.values[answerKey(name, question)];
    }
}

function answerState(editing) {
    return local.answers?.sessionId === editing.id ? local.answers : {sessionId: editing.id, values: {}};
}

function saveAnswer(editing, name, question, value) {
    const state = answerState(editing);
    persist({answers: {...state, values: {...state.values, [answerKey(name, question)]: value}}});
}

function isAnswerConfirmed(editing, name, question) {
    return answerState(editing).confirmed?.includes(answerKey(name, question)) ?? false;
}

async function confirmAnswer(editing, group, last) {
    if (busy) return;
    if (last) {
        const answers = queue.readAnswers(editing);
        await perform("review", async () => {
            await runEditor({...versionedFields(), answers});
            persist({answers: null});
        });
    } else {
        const state = answerState(editing);
        const confirmed = [...(state.confirmed ?? []), answerKey(group.names[0], group.question)];
        persist({answers: {...state, confirmed}});
        render();
    }
    queue.focusNext();
}

function renderEditing(editing, locked) {
    const entries = Object.values(editing?.fields ?? {});
    const questions = entries.some(entry => entry.status === "questions");
    const revisions = entries.some(entry => entry.status === "revision");
    queue.render(editing, locked);

    reviewButton.hidden = entries.length > 0;
    renderAiButton(reviewButton, busy === "review", locked);
    if (busy === "review") {
        reviewStatus.textContent = questions ? "Готовим правки с учётом ответов…" : "Проверяем текст заявки…";
    } else if (questions && revisions) {
        reviewStatus.textContent = "Просмотрите предложенные правки и ответьте на вопросы.";
    } else if (questions) {
        reviewStatus.textContent = "Ответьте на вопросы, чтобы получить варианты правок.";
    } else if (revisions) {
        reviewStatus.textContent = "Просмотрите предложенные правки.";
    } else if (editing?.can_proceed) {
        reviewStatus.textContent = "Проверка завершена. Можно перейти к выбору направлений.";
    } else {
        reviewStatus.textContent = "Заполните поля описания проекта и проверьте содержание";
    }
}

function activePlan(fields = editor.read()) {
    const match = draft.profile_match;
    return match?.seats && match.seats === Number(form.elements["team-seats"].value)
        && sameFields(fields, draft.application?.fields) ? match : null;
}

function renderMatchStatus(applied, legacyMatch) {
    if (busy === "match") {
        matchStatus.textContent = "Подбираем профили и распределяем места…";
    } else if (applied) {
        matchStatus.textContent = "Места распределены. Квоты можно изменить.";
    } else if (legacyMatch) {
        matchStatus.textContent = "Доступны рекомендации предыдущего подбора. Можно рассчитать для них новый план.";
    } else {
        matchStatus.textContent = "";
    }
}

function renderAiButton(button, running, disabled) {
    button.disabled = disabled;
    button.setAttribute("aria-busy", String(running));
}

function render() {
    const currentFields = editor.read();
    const unchanged = sameFields(currentFields, draft.application?.fields);
    const editing = unchanged ? draft.editing : null;
    const canMatch = Boolean(ready && editing?.can_proceed);
    const plan = activePlan(currentFields);
    const legacyMatch = unchanged && draft.profile_match && !draft.profile_match.seats;
    const quotas = local.detailsDirty ? local.details?.quotas : draft.application?.details?.quotas;
    const applied = Boolean(plan?.applied && sameFields(quotas ?? {}, plan.quotas ?? {}));
    const locked = Boolean(busy || !ready);

    if (fillExample) fillExample.disabled = locked;
    fieldsContainer.disabled = locked;
    if (authorReply) authorReply.disabled = locked;
    intake.setLocked(locked);
    picker.recommend(plan || legacyMatch ? draft.profile_match.recommended_profile_ids : []);
    picker.showAllocationErrors(local.detailsDirty ? null : draft.quota_errors);
    draftActions.hidden = !draft.application;
    cancelButton.disabled = locked || !draft.application;
    submitAction.hidden = !canMatch;
    renderAiButton(matchButton, busy === "match", locked || !canMatch || applied);
    nextStep.hidden = !canMatch;
    directionsPreview.hidden = canMatch;
    const activeStep = canMatch ? directionsStep : descriptionStep;
    const inactiveStep = canMatch ? descriptionStep : directionsStep;
    inactiveStep.removeAttribute("aria-current");
    activeStep.setAttribute("aria-current", "step");
    matchButton.querySelector(".ai-button-label").textContent = applied ? "Места распределены" : "Подобрать";
    submitButton.disabled = locked || !canMatch;
    submitButton.firstChild.textContent = busy === "submit" ? "Отправляем… " : "Отправить заявку ";
    renderEditing(editing, locked);
    renderMatchStatus(applied, legacyMatch);
}

function showError(message = "") {
    formError.hidden = !message;
    formError.textContent = message;
}

async function refreshDraft() {
    const {data} = await request(form.dataset.draftUrl);
    draft = data;
    if (draft.profile_match?.applied) draft.profile_match.quotas = draft.application.details.quotas;
}

function operationKey(kind, fields, seats) {
    const operation = local.operation;
    if (operation?.kind !== kind || operation.seats !== seats || !sameFields(fields, operation.fields)) {
        persist({operation: {kind, fields, seats, key: newOperationKey()}});
    }
    return local.operation.key;
}

function versionedFields() {
    return {
        fields: editor.read(),
        application_id: draft.application?.id ?? null,
        session_id: draft.editing?.id ?? null,
        revision: draft.editing?.revision ?? null,
    };
}

function syncServerFields() {
    editor.write(draft.application.fields);
    persist({
        fields: draft.application.fields,
        applicationId: draft.application.id,
        dirty: false,
        operation: null,
    });
}

async function runEditor(payload) {
    let operationKey = newOperationKey();
    try {
        await runOperation(form.dataset.reviewUrl, payload,
            () => operationKey, value => { operationKey = value; });
    } catch (error) {
        await refreshDraft();
        if (draft.application && sameFields(payload.fields, draft.application.fields)) syncServerFields();
        throw error;
    }
    await refreshDraft();
    syncServerFields();
}

async function decide(field, action) {
    try {
        const {data} = await request(form.dataset.decisionUrl, {...versionedFields(), field, action});
        draft = {...draft, ...data, profile_match: null};
        syncServerFields();
    } catch (error) {
        if (error.status === 409) {
            await refreshDraft();
            if (draft.application) syncServerFields();
        }
        throw error;
    }
}

async function matchProfiles(replace) {
    await flushIntake();
    const fields = editor.read();
    const seats = Number(form.elements["team-seats"].value);
    const expectedQuotas = draft.application.details.quotas ?? {};
    operationKey("match", fields, seats);
    let plan;
    try {
        plan = await runOperation(
            form.dataset.matchUrl, {...fields, seats},
            () => local.operation.key,
            key => persist({operation: {...local.operation, key}}),
        );
    } catch (error) {
        if (error instanceof RequestError && [400, 404, 409, 502, 503].includes(error.status)) {
            persist({operation: null});
        }
        try {
            await refreshDraft();
        } catch {
            ready = false;
        }
        throw error;
    }
    const {data} = await request(form.dataset.applyPlanUrl, {
        application_id: draft.application.id,
        match_id: plan.id,
        seats,
        fields,
        expected_quotas: expectedQuotas,
        replace,
    });
    draft = {...draft, ...data, profile_match: {...plan, applied: true, quotas: data.application.details.quotas}};
    intake.write(data.application.details);
    persist({details: intake.read(), detailsDirty: false, pendingSubmission: null});
    picker.recommend(plan.recommended_profile_ids);
    picker.openRecommended();
    syncServerFields();
}

async function perform(kind, action) {
    if (busy) return;
    busy = kind;
    editor.clearErrors();
    intake.clearErrors();
    showError();
    render();
    let firstInvalid;
    try {
        await action();
    } catch (error) {
        if (error instanceof RequestError) {
            firstInvalid = editor.showErrors(error.fields);
            intake.showErrors(error.fields);
            if (kind === "submit" && Object.keys(error.fields).length) {
                showError(Object.entries(error.fields).flatMap(([name, messages]) => {
                    const control = form.elements.namedItem(name);
                    const label = control?.labels?.[0]?.textContent.trim();
                    return messages.map(message => label ? `${label} ${message}` : message);
                }).join("\n"));
            } else {
                showError(firstInvalid ? "" : error.message);
            }
        } else {
            showError(error.message);
        }
    } finally {
        busy = "";
        render();
        firstInvalid?.focus();
        if (!formError.hidden) formError.scrollIntoView({block: "nearest"});
    }
}

function showConfirmation(id) {
    document.getElementById("confirmation-number").textContent = `Номер заявки: ${id}`;
    form.hidden = true;
    confirmation.hidden = false;
    confirmation.focus();
}

async function submitPending(payload) {
    persist({pendingSubmission: payload});
    try {
        const {data} = await request(form.dataset.submitUrl, payload);
        local = {};
        persist({submittedId: data.application_number});
        showConfirmation(data.application_number);
    } catch (error) {
        if (error instanceof RequestError && error.status < 500) {
            persist({pendingSubmission: null});
        }
        throw error;
    }
}

async function initialize() {
    if (form.dataset.revisionPrepareUrl) {
        try {
            await request(form.dataset.revisionPrepareUrl, {});
            window.location.reload();
        } catch (error) {
            showError(error.message);
        }
        return;
    }
    editor.write(local.fields);
    if (authorReply) authorReply.value = local.authorReply ?? "";
    if (local.submittedId) {
        showConfirmation(local.submittedId);
        return;
    }
    if (local.pendingSubmission) {
        try {
            await submitPending(local.pendingSubmission);
            return;
        } catch (error) {
            showError(error.message);
        }
    }
    try {
        await refreshDraft();
        if (local.applicationId && local.applicationId !== draft.application?.id) {
            local = {};
            saveDraft(local);
        }
        editor.write(
            local.dirty !== false || !draft.application ? local.fields ?? draft.application?.fields : draft.application.fields,
        );
        intake.write(local.detailsDirty ? local.details : draft.application?.details ?? local.details ?? draft.initial);
        ready = true;
        if (local.detailsDirty) flushIntake().catch(() => {});
    } catch {
        showError("Не удалось открыть черновик. Обновите страницу и попробуйте снова.");
    }
    render();
}

fillExample?.addEventListener("click", async () => {
    const {example} = await import("./examples.js");
    if (busy || !ready) return;
    const current = editor.read();
    const details = intake.read();
    const hasData = draft.application || local.detailsDirty || Object.values(current).some(Boolean);
    if (hasData && !window.confirm("Заменить данные первого этапа тестовым примером?")) return;

    const {fields, ...sample} = example(current.title);
    editor.clearErrors();
    intake.clearErrors();
    editor.write(fields);
    intake.write({
        ...details,
        ...sample,
        applicant: {
            ...sample.applicant,
            regulation: details.applicant.regulation,
            consent: details.applicant.consent,
            email: draft.initial?.applicant?.email || sample.applicant.email,
        },
    });
    persist({fields: editor.read(), dirty: true, operation: null, answers: null, pendingSubmission: null});
    showError();
    saveDetails(intake.read());
});

editor.onInput(() => {
    persist({fields: editor.read(), applicationId: draft.application?.id, dirty: true, pendingSubmission: null});
    showError();
    render();
});

reviewButton.addEventListener("click", async () => {
    await perform("review", async () => {
        await flushIntake();
        await runEditor(versionedFields());
    });
    if (formError.hidden) queue.focusNext();
});
matchButton.addEventListener("click", async () => {
    const replace = Object.values(intake.read().quotas).some(value => Number(value) !== 0);
    if (replace && !window.confirm("Подбор заменит текущие квоты. Продолжить?")) return;
    await perform("match", () => matchProfiles(replace));
    if (formError.hidden) document.getElementById("profile-search").focus();
});
cancelButton.addEventListener("click", () => {
    if (!window.confirm("Удалить черновик заявки, результаты проверки и выбор направлений?")) return;
    perform("cancel", async () => {
        clearTimeout(intakeTimer);
        if (intakeSave) await intakeSave.catch(() => {});
        const url = form.dataset.cancelUrl.replace("/0/", `/${draft.application.id}/`);
        await request(url, {});
        draft = {};
        local = {};
        saveDraft(local);
        editor.write();
        intake.write();
        intakeStatus.textContent = "";
        picker.reset();
    });
});
form.addEventListener("submit", event => {
    event.preventDefault();
    if (submitButton.disabled) return;
    const payload = {
        ...(authorReply ? {author_reply: authorReply.value} : {}),
        application_id: draft.application.id,
        match_id: activePlan()?.id ?? null,
        fields: editor.read(),
        selected_profile_ids: picker.selectedIds(),
        details: intake.read(),
    };
    perform("submit", async () => {
        clearTimeout(intakeTimer);
        if (intakeSave) await intakeSave.catch(() => {});
        await submitPending(payload);
    });
});
authorReply?.addEventListener("input", () => persist({authorReply: authorReply.value, pendingSubmission: null}));
document.getElementById("new-application")?.addEventListener("click", () => {
    local = {};
    saveDraft(local);
    window.location.reload();
});

initialize();
