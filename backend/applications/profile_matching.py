import json
import re
from functools import partial
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from ai.configuration import get_chat_client, provider_name, required_setting
from ai.contracts import required_object, strict_json_format
from ai.responses import response_content

from .llm_operations import OPERATION_HTTP_STATUS, Status, complete_call, expire_running_calls
from showcase.models import ProjectApplication
from .profile_catalog import profile_ids, profile_prompt
from .prompts import PromptTexts
from .review_models import ReviewCall
from .reviews import can_match_profiles
from .seat_allocation import allocation_plan, reserve_size


MATCH_STAGE = "profile_matcher"


def catalog_names(catalog):
    return {
        int(profile_id): name.strip()
        for profile_id, name in re.findall(r"^## (\d+) (.+)$", catalog, re.MULTILINE)
    }


def profile_match_format(catalog_ids):
    return strict_json_format("profile_match", {
        "profile_ids": {"type": "array", "items": {"type": "integer", "enum": list(catalog_ids)}},
    })


def parse_profile_ids(content, catalog_ids, *, legacy=False):
    result = json.loads(content)
    if legacy:
        ids = result
    elif isinstance(result, dict) and result.keys() == {"profile_ids"}:
        ids = result["profile_ids"]
    else:
        raise ValueError("В ответе отсутствует список направлений profile_ids.")
    if not isinstance(ids, list) or any(type(value) is not int for value in ids):
        raise ValueError("Ожидался массив номеров направлений.")
    selected = set(ids)
    if len(selected) != len(ids) or not selected.issubset(catalog_ids):
        raise ValueError("Повторяющийся или неизвестный номер направления.")
    return [profile_id for profile_id in catalog_ids if profile_id in selected]


def seat_plan_format(catalog_ids):
    return strict_json_format("profile_seat_plan", {
        "profiles": {"type": "array", "items": required_object({
            "profile_id": {"type": "integer", "enum": list(catalog_ids)},
            "seats": {"type": "integer"},
        })},
    })


def parse_seat_plan(content, catalog_ids, *, primary_seats):
    result = json.loads(content)
    if not isinstance(result, dict) or result.keys() != {"profiles"} or not isinstance(result["profiles"], list):
        raise ValueError("Некорректный план распределения.")
    profiles = {}
    for entry in result["profiles"]:
        if not isinstance(entry, dict) or entry.keys() != {"profile_id", "seats"}:
            raise ValueError("Некорректная квота профиля.")
        profile, seats = entry["profile_id"], entry["seats"]
        if type(profile) is not int or profile not in catalog_ids or profile in profiles or type(seats) is not int or seats <= 0:
            raise ValueError("Некорректная квота профиля.")
        profiles[profile] = seats
    if sum(profiles.values()) != primary_seats:
        raise ValueError("Неверная сумма мест.")
    return profiles


def match_with_plan(call):
    recommended = None
    plan = None
    seats = call.request.get("seat_plan_size")
    if call.status == Status.SUCCESS:
        names = catalog_names(call.request["messages"][1]["content"])
        content = response_content(call.response)
        if seats is None:
            recommended = parse_profile_ids(content, names, legacy="response_format" not in call.request)
        else:
            primary = parse_seat_plan(content, names, primary_seats=seats - reserve_size(seats))
            recommended = sorted(primary)
            plan = allocation_plan(call.application.allocation_key, seats, primary, names)
    return {
        "id": call.pk,
        "status": call.status,
        "recommended_profile_ids": recommended,
        "error": call.error,
        "operation_key": call.operation_key,
        **({"seats": seats, "allocation": plan} if seats is not None else {}),
    }


def match_state(call):
    state = match_with_plan(call)
    plan = state.pop("allocation", None)
    if plan:
        quotas = call.application.details.get("quotas", {})
        state["applied"] = quotas == {f"profile:{row['profile_id']}": str(row["seats"]) for row in plan}
    return state


def latest_match(application, fields, seats=None):
    calls = application.llm_calls.filter(stage=MATCH_STAGE, status=Status.SUCCESS, application_fields=fields)
    if seats is not None:
        return calls.filter(request__seat_plan_size=seats).order_by("-finished_at", "-pk").first()
    return calls.filter(request__seat_plan_size__isnull=True).order_by("-finished_at", "-pk").first()


def planned_seats(details):
    value = str(details.get("team", {}).get("seats", "25"))
    if value.isascii() and value.isdecimal() and 1 <= int(value) <= 2**31 - 1:
        return int(value)
    return None


def match_response(call):
    return match_state(call), OPERATION_HTTP_STATUS[call.status]


def match_messages(prompts, fields, primary_seats=None):
    data = {"fields": fields}
    instructions = prompts.profile_matcher
    if primary_seats is not None:
        data["primary_seats"] = primary_seats
        instructions += (
            "\n\nДля плана квот применяй критерии выше, чтобы выбрать профили для основных работ. "
            "Выбери столько профилей, скольким можно выделить хотя бы одно место. "
            "Распредели ровно primary_seats из входных данных, отдавая больше мест профилям для ключевых задач. "
            "Верни объект profiles со строками profile_id и seats согласно JSON-схеме. "
            "Список номеров из предыдущей инструкции замени этим форматом."
        )
    encoded = json.dumps(data, ensure_ascii=False)
    encoded = encoded.replace("<", r"\u003c").replace(">", r"\u003e")
    return [
        {"role": "system", "content": instructions},
        {"role": "system", "content": prompts.profiles},
        {"role": "user", "content": f"<application_data>\n{encoded}\n</application_data>"},
    ]


def run_profile_match(session_key, fields, operation_key, seats=None):
    with transaction.atomic():
        application = ProjectApplication.objects.filter(
            session_key=session_key, intake_status=ProjectApplication.IntakeStatus.DRAFT
        ).first()
        if application is None:
            return {"error": "Сначала отредактируйте заявку."}, 409

        if seats is not None and planned_seats(application.details) != seats:
            return {"error": "Число участников изменилось. Обновите черновик."}, 409

        expire_running_calls(application)
        calls = application.llm_calls.filter(stage=MATCH_STAGE)
        prior = calls.filter(operation_key=operation_key).first() if operation_key else None
        active = prior or calls.filter(status=Status.RUNNING).first()
        if active:
            if active.application_fields != fields or active.request.get("seat_plan_size") != seats:
                return {"error": "Запрос подбора относится к другому тексту заявки."}, 409
            return match_response(active)

        if application.llm_calls.filter(status=Status.RUNNING).exists():
            return {"error": "Дождитесь завершения проверки заявки."}, 409
        if not can_match_profiles(application, fields):
            return {"error": "Завершите проверку текущего текста заявки и разберите правки и вопросы."}, 409

        cached = latest_match(application, fields, seats)
        if cached:
            if application.fields != fields:
                application.update_fields(fields)
            return match_response(cached)

        try:
            client = get_chat_client()
            model = required_setting("AI_MODEL")
            provider = provider_name()
            prompts = PromptTexts.objects.get(pk=1)
            prompts.profiles = profile_prompt()
            catalog_ids = tuple(catalog_names(prompts.profiles))
            if not catalog_ids or set(catalog_ids) != profile_ids():
                raise ImproperlyConfigured("Справочник подбора направлений настроен неверно.")
        except ImproperlyConfigured as error:
            return {"error": str(error)}, 503

        if application.fields != fields:
            application.update_fields(fields)
        primary_seats = seats - reserve_size(seats) if seats is not None else None
        response_format = seat_plan_format(catalog_ids) if seats is not None else profile_match_format(catalog_ids)
        validator = (partial(parse_seat_plan, catalog_ids=catalog_ids, primary_seats=primary_seats)
                     if seats is not None else partial(parse_profile_ids, catalog_ids=catalog_ids))
        call = ReviewCall.objects.create(
            application=application,
            stage=MATCH_STAGE,
            operation_key=operation_key or uuid4(),
            model=model,
            provider=provider,
            application_fields=fields,
            request={
                "model": model,
                "messages": match_messages(prompts, fields, primary_seats),
                "response_format": response_format,
                **({"seat_plan_size": seats} if seats is not None else {}),
            },
        )

    complete_call(
        call, client, validator,
        "ИИ-сервис вернул некорректное распределение мест." if seats is not None
        else "ИИ-сервис вернул некорректные номера направлений.",
    )
    return match_response(call)
