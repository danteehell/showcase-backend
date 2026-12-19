from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .author_access import revision_scope
from .forms import json_object, validated_fields
from .ownership import with_applicant_name
from .intake import draft_details
from .llm_operations import Status, expire_running_calls
from showcase.models import APPLICATION_FIELDS, ProjectApplication
from .profile_matching import latest_match, match_state, planned_seats
from .seat_allocation import allocation_state
from .reviews import decide_revision, editing_state, run_review


def owner_session_key(request):
    scope = revision_scope(request)
    if scope:
        return scope.revision_draft.session_key
    if request.user.is_authenticated:
        from .ownership import account_key
        return account_key(request)
    if request.session.session_key is None:
        request.session.create()
    request.session["guest_draft_key"] = request.session.session_key
    return request.session.session_key


@never_cache
@require_GET
def form_token(request):
    # Login rotates the CSRF token but retains the guest's form session.
    storage = request.headers.get("X-Form-Storage")
    if not storage or storage != request.session.get("form_storage"):
        return JsonResponse({"error": "Сеанс изменился. Скопируйте введённые данные перед обновлением страницы."}, status=403)
    return JsonResponse({"token": get_token(request)})


@never_cache
@require_GET
@ensure_csrf_cookie
def draft(request):
    application = ProjectApplication.objects.filter(
        session_key=owner_session_key(request), intake_status=ProjectApplication.IntakeStatus.DRAFT
    ).first()
    if application is None:
        if request.user.is_authenticated:
            return JsonResponse({"application": None, "initial": {"applicant": {
                "name": request.user.get_full_name(), "email": request.user.email,
            }}})
        return JsonResponse({"application": None})
    application.details = with_applicant_name(application.details, application.applicant)
    seats = planned_seats(application.details)
    match = latest_match(application, application.fields, seats) or latest_match(application, application.fields)
    return JsonResponse({
        "application": application.as_draft(),
        "quota_errors": allocation_state(application.allocation_key, application.details.get("quotas", {}))["errors"],
        "editing": editing_state(application),
        "profile_match": match_state(match) if match else None,
        **({"selected_profile_ids": application.selected_profile_ids} if request.headers.get("X-Application-Revision") else {}),
    })


@require_POST
@transaction.atomic
def save_intake(request):
    if request.content_type != "application/json":
        return JsonResponse({"error": "Ожидался application/json."}, status=415)
    try:
        payload = json_object(request.body)
        details = draft_details(payload.get("details"))
        application_id = payload.get("application_id")
        if application_id is not None and (type(application_id) is not int or not 0 < application_id < 2**63):
            raise ValidationError({"__all__": ["Некорректный номер черновика."]})
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)

    owner = owner_session_key(request)
    drafts = ProjectApplication.objects.select_for_update().filter(session_key=owner, intake_status=ProjectApplication.IntakeStatus.DRAFT)
    if application_id is None:
        application, _ = drafts.get_or_create(session_key=owner, intake_status=ProjectApplication.IntakeStatus.DRAFT, defaults={"details": details})
    else:
        application = drafts.filter(pk=application_id).first()
        if application is None:
            return JsonResponse({"error": "Черновик больше недоступен."}, status=409)
    application.details = with_applicant_name(details, application.applicant)
    application.save(update_fields=["details", "updated_at"])
    return JsonResponse({
        "application": application.as_draft(),
        "quota_errors": allocation_state(application.allocation_key, details["quotas"])["errors"],
    })


@require_POST
@transaction.atomic
def cancel_draft(request, application_id):
    if request.headers.get("X-Application-Revision") is not None:
        return JsonResponse({"error": "Черновик повторной подачи нельзя удалить."}, status=409)
    if not 0 < application_id < 2**63:
        return JsonResponse({"error": "Некорректный номер заявки."}, status=400)

    application = ProjectApplication.objects.select_for_update().filter(
        pk=application_id, session_key=owner_session_key(request)
    ).first()
    if application is None:
        return JsonResponse({"application": None})
    if application.intake_status != ProjectApplication.IntakeStatus.DRAFT:
        return JsonResponse({"error": "Заявка уже отправлена."}, status=409)

    expire_running_calls(application)
    if application.llm_calls.filter(status=Status.RUNNING).exists():
        return JsonResponse({"error": "Дождитесь завершения проверки или подбора направлений."}, status=409)

    application.delete()
    return JsonResponse({"application": None})


@require_POST
def review(request):
    if request.content_type != "application/json":
        return JsonResponse({"errors": {"__all__": ["Ожидался application/json."]}}, status=415)
    try:
        payload = editing_payload(request, extra=("answers",))
        if "answers" in payload:
            payload["answers"] = normalized_answers(payload["answers"])
        operation_key = parse_operation_key(request)
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)

    session_key = owner_session_key(request)
    result, status = run_review(session_key, payload, operation_key)
    response = JsonResponse(result, status=status)
    if (not request.user.is_authenticated and status >= 500 and not request.headers.get("X-Application-Revision")
            and request.COOKIES.get(settings.SESSION_COOKIE_NAME) != session_key):
        set_owner_cookie(request, response)
    return response


def editing_payload(request, *, extra):
    payload = json_object(request.body)
    application_id = payload.get("application_id")
    revision = payload.get("revision")
    session_id = payload.get("session_id")
    if application_id is not None and (type(application_id) is not int or not 0 < application_id < 2**63):
        raise ValidationError({"__all__": ["Некорректный номер черновика."]})
    if session_id is not None:
        try:
            session_id = str(UUID(session_id))
        except (AttributeError, TypeError, ValueError) as error:
            raise ValidationError({"__all__": ["Некорректный номер сессии редактирования."]}) from error
    if (
        (session_id is None) != (revision is None)
        or revision is not None and (type(revision) is not int or revision < 0)
    ):
        raise ValidationError({"__all__": ["Некорректная версия редактора."]})
    return {
        **{name: payload[name] for name in extra if name in payload},
        "fields": validated_fields(payload.get("fields")),
        "application_id": application_id,
        "session_id": session_id,
        "revision": revision,
    }


def normalized_answers(answers):
    if not isinstance(answers, dict) or any(name not in APPLICATION_FIELDS for name in answers):
        raise ValidationError({"__all__": ["Ожидался объект с ответами по полям."]})
    normalized = {}
    for name in APPLICATION_FIELDS:
        if name not in answers:
            continue
        values = answers[name]
        if not isinstance(values, list) or not 1 <= len(values) <= 5 or any(
            not isinstance(value, str) or not 1 <= len(value.strip()) <= 1500
            or any(0xD800 <= ord(char) <= 0xDFFF for char in value)
            for value in values
        ):
            raise ValidationError({"__all__": ["Ответ на вопрос должен содержать от 1 до 1500 символов."]})
        normalized[name] = [value.strip() for value in values]
    return normalized


@require_POST
def editing_decision(request):
    if request.content_type != "application/json":
        return JsonResponse({"errors": {"__all__": ["Ожидался application/json."]}}, status=415)
    try:
        payload = editing_payload(request, extra=("field", "action"))
        if (
            not payload["application_id"] or not payload["session_id"]
            or payload.get("field") not in APPLICATION_FIELDS
            or payload.get("action") not in ("applied", "skipped")
        ):
            raise ValidationError({"__all__": ["Некорректное решение по правке."]})
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)
    result, status = decide_revision(owner_session_key(request), payload)
    return JsonResponse(result, status=status)


def parse_operation_key(request):
    key = request.headers.get("Idempotency-Key")
    if key is None:
        return None
    try:
        return str(UUID(key))
    except ValueError as error:
        raise ValidationError({"__all__": ["Idempotency-Key должен быть UUID."]}) from error


def set_owner_cookie(request, response):
    session = request.session
    max_age = None if session.get_expire_at_browser_close() else session.get_expiry_age()
    response.set_cookie(
        settings.SESSION_COOKIE_NAME, session.session_key, max_age=max_age,
        path=settings.SESSION_COOKIE_PATH, domain=settings.SESSION_COOKIE_DOMAIN,
        secure=settings.SESSION_COOKIE_SECURE, httponly=settings.SESSION_COOKIE_HTTPONLY,
        samesite=settings.SESSION_COOKIE_SAMESITE,
    )
