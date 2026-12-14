import hashlib
import json
from functools import partial
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import transaction

from ai.configuration import get_chat_client, provider_name, required_setting
from ai.responses import response_content

from .llm_operations import OPERATION_HTTP_STATUS, Status, complete_call, expire_running_calls
from showcase.models import APPLICATION_FIELDS, ProjectApplication
from .prompts import PromptTexts
from .review_content import editing_messages, parse_editing
from .review_schema import editing_response_format


EDITING_STAGE = "editing"
STALE = {"error": "Текст или состояние редактора изменилось. Откройте актуальную версию черновика."}


def editing_state(application):
    state = application.editing_session
    if not state:
        return None
    return {
        "id": state["id"],
        "revision": state["revision"],
        "fields": state["fields"],
        "answers": state["answers"],
        "clarifications": state.get("clarifications", []),
        "can_proceed": can_match_profiles(application, application.fields),
    }


def can_match_profiles(application, fields):
    entries = application.editing_session.get("fields", {})
    return (
        fields == application.fields
        and entries.keys() == set(APPLICATION_FIELDS)
        and all(entry["status"] in ("unchanged", "applied", "skipped") for entry in entries.values())
    )


def same_version(state, payload):
    return (state.get("id"), state.get("revision")) == (payload["session_id"], payload["revision"])


def call_response(call):
    return {
        "id": call.pk,
        "status": call.status,
        "operation_key": str(call.operation_key),
        "error": call.error,
    }, OPERATION_HTTP_STATUS[call.status]


def completed_round(application, state, entries, clarifications):
    state["fields"].update(entries)
    state["clarifications"] = clarifications
    state["answers"] = {}
    state["revision"] += 1
    application.save(update_fields=["editing_session", "updated_at"])


def answer_pairs(answers, entries):
    open_questions = {
        name: entries[name]["questions"]
        for name in APPLICATION_FIELDS if entries.get(name, {}).get("status") == "questions"
    }
    if not open_questions or answers.keys() != open_questions.keys():
        raise ValidationError("Ответьте на все открытые вопросы редактора.")
    pairs = {}
    for name, questions in open_questions.items():
        values = answers[name]
        if len(values) != len(questions):
            raise ValidationError("Ответьте на все открытые вопросы редактора.")
        pairs[name] = [
            {"question": question, "answer": answer}
            for question, answer in zip(questions, values)
        ]
    return pairs


def resumes_initial_round(call, state, payload):
    return (
        payload["application_id"] == call.application_id
        and payload["session_id"] == state["id"]
        and payload["revision"] == 0
        and "answers" not in payload
        and "answers" not in call.request["client_input"]
        and payload["fields"] == call.application_fields
    )


def existing_call(calls, state, payload, operation_key):
    if not state:
        return None
    if operation_key:
        prior = calls.filter(operation_key=operation_key).first()
        if prior:
            if prior.request["session_id"] == state["id"] and (
                prior.request["client_input"] == payload or resumes_initial_round(prior, state, payload)
            ):
                return call_response(prior)
            return STALE, 409
    prior = calls.filter(
        request__session_id=state["id"],
        request__client_input=payload,
        status__in=[Status.RUNNING, Status.SUCCESS],
    ).order_by("-pk").first()
    return call_response(prior) if prior else None


def run_review(session_key, payload, operation_key=None):
    with transaction.atomic():
        application = ProjectApplication.objects.filter(
            session_key=session_key, intake_status=ProjectApplication.IntakeStatus.DRAFT
        ).first()
        fields = payload["fields"]
        answers = payload.get("answers")
        if application is None:
            if payload["application_id"] is not None or answers is not None or payload["session_id"] is not None:
                return STALE, 409
            application, created = ProjectApplication.objects.select_for_update().get_or_create(
                session_key=session_key, intake_status=ProjectApplication.IntakeStatus.DRAFT, defaults=fields,
            )
            expected_id = None if created else application.pk
        else:
            expected_id = application.pk
        expire_running_calls(application)
        state = application.editing_session
        calls = application.llm_calls.filter(stage=EDITING_STAGE)
        prior = existing_call(calls, state, payload, operation_key)
        if prior:
            return prior
        if payload["application_id"] != expected_id or not same_version(state, payload):
            return STALE, 409

        active = calls.filter(status=Status.RUNNING).first()
        if active and resumes_initial_round(active, state, payload):
            return call_response(active)
        if active or application.llm_calls.filter(status=Status.RUNNING).exists():
            return {"error": "Дождитесь завершения проверки или подбора направлений."}, 409

        if answers is not None:
            if not state or application.fields != fields:
                return STALE, 409
            try:
                pairs = answer_pairs(answers, state["fields"])
            except ValidationError as error:
                return {"error": error.messages[0]}, 400
            names = list(pairs)
            clarifications = state["clarifications"] + [pairs]
            state["answers"] = {name: [pair["answer"] for pair in items] for name, items in pairs.items()}
            application.save(update_fields=["editing_session", "updated_at"])
        else:
            if state and fields == application.fields and state["fields"]:
                return {"status": Status.SUCCESS}, 200
            if not state or fields != application.fields:
                state = application.editing_session = {
                    "id": str(uuid4()), "revision": 0, "original": fields,
                    "fields": {}, "clarifications": [], "answers": {},
                }
                application.update_fields({**fields, "editing_session": state})
            names = list(APPLICATION_FIELDS)
            clarifications = []

        prompts = PromptTexts.objects.get(pk=1)
        messages = editing_messages(
            prompts.editing, prompts.editing_follow_up, state["original"], fields, clarifications, names,
        )
        response_format = editing_response_format(names)
        fingerprint = hashlib.sha256(json.dumps(
            [messages, response_format], ensure_ascii=True, sort_keys=True
        ).encode()).hexdigest()
        parse = partial(parse_editing, expected_fields=names, current_fields=fields)
        cached = calls.filter(status=Status.SUCCESS, request__fingerprint=fingerprint).order_by("-pk").first()
        if cached:
            completed_round(application, state, parse(response_content(cached.response)), clarifications)
            return call_response(cached)
        try:
            client = get_chat_client()
            model = required_setting("AI_MODEL")
            provider = provider_name()
        except ImproperlyConfigured as error:
            return {"error": str(error)}, 503

        call = calls.create(
            application=application,
            stage=EDITING_STAGE,
            operation_key=operation_key or uuid4(),
            model=model,
            provider=provider,
            application_fields=fields,
            request={
                "model": model,
                "messages": messages,
                "response_format": response_format,
                "fingerprint": fingerprint,
                "client_input": payload,
                "session_id": state["id"],
            },
        )

    complete_call(
        call, client, parse, "Не удалось проверить текст заявки. Попробуйте ещё раз.",
        on_success=lambda entries: completed_round(application, state, entries, clarifications),
    )
    return call_response(call)


@transaction.atomic
def decide_revision(session_key, payload):
    application = ProjectApplication.objects.filter(
        pk=payload["application_id"], session_key=session_key, intake_status=ProjectApplication.IntakeStatus.DRAFT
    ).first()
    if application is None:
        return {"error": "Черновик не найден."}, 404
    state = application.editing_session
    if not state or state["id"] != payload["session_id"]:
        return STALE, 409
    name = payload["field"]
    action = payload["action"]
    entry = state["fields"].get(name, {})
    if entry.get("status") == action:
        return {"application": application.as_draft(), "editing": editing_state(application)}, 200
    if (
        not same_version(state, payload) or entry.get("status") != "revision"
        or payload["fields"] != application.fields
    ):
        return STALE, 409
    expire_running_calls(application)
    if application.llm_calls.filter(status=Status.RUNNING).exists():
        return {"error": "Дождитесь завершения проверки или подбора направлений."}, 409

    entry["status"] = action
    state["revision"] += 1
    updates = {"editing_session": state}
    if action == "applied":
        updates[name] = entry["text"]
    application.update_fields(updates)
    return {"application": application.as_draft(), "editing": editing_state(application)}, 200
