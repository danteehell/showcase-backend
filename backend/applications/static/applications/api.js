const pause = (milliseconds) => new Promise(resolve => setTimeout(resolve, milliseconds));

export class RequestError extends Error {
    constructor(status, data) {
        super(data.error || data.errors?.__all__?.[0] || "Не удалось выполнить запрос. Попробуйте ещё раз.");
        this.status = status;
        this.fields = data.errors || {};
    }
}

export async function request(url, payload, csrfToken, operationKey) {
    const options = {headers: {"Accept": "application/json"}, cache: "no-store"};
    const revision = document.getElementById("application-form")?.dataset.revision;
    if (revision) options.headers["X-Application-Revision"] = revision;
    if (payload !== undefined) {
        options.method = "POST";
        options.headers["Content-Type"] = "application/json";
        options.headers["X-CSRFToken"] = csrfToken;
        if (operationKey) options.headers["Idempotency-Key"] = operationKey;
        options.body = JSON.stringify(payload);
    }
    const response = await fetch(url, options);
    const data = response.headers.get("Content-Type")?.includes("application/json")
        ? await response.json()
        : {};
    if (!response.ok) throw new RequestError(response.status, data);
    return {status: response.status, data};
}

export async function runOperation(url, fields, csrfToken, getKey, setKey) {
    for (let attempt = 0; attempt < 35; attempt += 1) {
        const {status, data} = await request(url, fields, csrfToken, getKey());
        if (status !== 202) return data;
        if (data.operation_key) setKey(data.operation_key);
        await pause(2000);
    }
    throw new Error("Запрос ещё выполняется. Повторите действие, чтобы проверить результат.");
}

export function newOperationKey() {
    const random = crypto.getRandomValues(new Uint8Array(16));
    random[6] = (random[6] & 15) | 64;
    random[8] = (random[8] & 63) | 128;
    const hex = Array.from(random, byte => byte.toString(16).padStart(2, "0")).join("");
    return hex.replace(/^(........)(....)(....)(....)(............)$/, "$1-$2-$3-$4-$5");
}
