const revisionDraft = document.getElementById("application-form")?.dataset.revisionDraft;
const key = revisionDraft ? `project-application-revision-${revisionDraft}` : "project-application-" + document.getElementById("application-form").dataset.storage;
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
