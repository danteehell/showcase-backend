const form = document.getElementById("application-form");
const revisionDraft = form?.dataset.revisionDraft;
const key = revisionDraft
    ? `project-application-revision-${form.dataset.storage}-${revisionDraft}`
    : `project-application-${form.dataset.storage}`;
let memory = {};

export function readDraft() {
    try {
        return JSON.parse(sessionStorage.getItem(key)) || memory;
    } catch {
        return memory;
    }
}

export function saveDraft(values) {
    memory = values;
    try {
        sessionStorage.setItem(key, JSON.stringify(values));
    } catch {
        return;
    }
}
