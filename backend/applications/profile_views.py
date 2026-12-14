from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from .author_access import revision_scope
from .forms import json_object, validated_fields
from showcase.models import ProjectApplication
from .profile_catalog import profile_ids, faculties
from .profile_matching import latest_match, match_with_plan, planned_seats, run_profile_match
from .reviews import can_match_profiles
from .seat_allocation import allocation_state
from .submissions import submit_application
from .views import owner_session_key, parse_operation_key


@require_GET
def profile_catalog(request):
    return JsonResponse({"faculties": faculties()})


def json_content_type_error():
    return JsonResponse({"errors": {"__all__": ["Ожидался application/json."]}}, status=415)


@require_POST
def match_profiles(request):
    if request.content_type != "application/json":
        return json_content_type_error()
    try:
        payload = json_object(request.body)
        seats = payload.get("seats")
        if "seats" in payload and (type(seats) is not int or not 1 <= seats <= 2**31 - 1):
            raise ValidationError({"team-seats": ["Укажите положительное целое число участников."]})
        fields = validated_fields({key: value for key, value in payload.items() if key != "seats"})
        operation_key = parse_operation_key(request)
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)
    result, status = run_profile_match(owner_session_key(request), fields, operation_key, seats)
    return JsonResponse(result, status=status)


@require_POST
@transaction.atomic
def apply_profile_plan(request):
    if request.content_type != "application/json":
        return json_content_type_error()
    try:
        payload = json_object(request.body)
        if any(type(payload.get(key)) is not int or not 0 < payload[key] < 2**63
               for key in ("application_id", "match_id", "seats")):
            raise ValidationError({"__all__": ["Укажите черновик, план и число мест."]})
        fields = validated_fields(payload.get("fields", {}))
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)

    application = ProjectApplication.objects.select_for_update().filter(
        pk=payload["application_id"], session_key=owner_session_key(request), intake_status=ProjectApplication.IntakeStatus.DRAFT,
    ).first()
    if not application or not can_match_profiles(application, fields) or application.fields != fields:
        return JsonResponse({"error": "План относится к другой версии заявки."}, status=409)
    seats = planned_seats(application.details)
    match = latest_match(application, fields, seats) if seats == payload["seats"] else None
    if not match or match.pk != payload["match_id"]:
        return JsonResponse({"error": "План относится к другому числу участников или версии заявки."}, status=409)

    old_quotas = application.details.get("quotas", {})
    allocation = match_with_plan(match)["allocation"]
    known_ids = profile_ids()
    if any(row["profile_id"] not in known_ids for row in allocation):
        return JsonResponse({"error": "Каталог профилей изменился. Выполните подбор заново."}, status=409)
    quotas = {f"profile:{row['profile_id']}": str(row["seats"]) for row in allocation}
    if old_quotas != quotas and old_quotas != payload.get("expected_quotas"):
        return JsonResponse({"error": "Квоты уже изменились. Обновите черновик."}, status=409)
    if old_quotas != quotas and any(value not in ("", "0", 0) for value in old_quotas.values()) and payload.get("replace") is not True:
        return JsonResponse({"error": "Подтвердите замену текущих квот."}, status=409)
    application.details = {**application.details, "quotas": quotas}
    application.save(update_fields=["details", "updated_at"])
    return JsonResponse({
        "application": application.as_draft(),
        "quota_errors": allocation_state(application.allocation_key, quotas)["errors"],
    })


def submission_values(body):
    payload = json_object(body)
    required = {"application_id", "match_id", "fields", "selected_profile_ids", "details"}
    if not required <= payload.keys() <= required | {"author_reply"}:
        raise ValidationError({"__all__": ["Передайте заявку, текст, дополнительные сведения, направления и номер подбора или null."]})

    for name in ("application_id", "match_id"):
        value = payload[name]
        if name == "match_id" and value is None:
            continue
        if type(value) is not int or not 0 < value < 2**63:
            raise ValidationError({name: ["Ожидался положительный целый идентификатор."]})

    known_ids = profile_ids()
    ids = payload["selected_profile_ids"]
    if not isinstance(ids, list) or any(type(value) is not int or value not in known_ids for value in ids):
        raise ValidationError({"selected_profile_ids": ["Переданы неизвестные номера направлений."]})
    if len(set(ids)) != len(ids):
        raise ValidationError({"selected_profile_ids": ["Номера направлений должны быть уникальными."]})

    author_reply = payload.get("author_reply", "")
    if not isinstance(author_reply, str) or len(author_reply) > 5000 or any(
        char == "\x00" or 0xD800 <= ord(char) <= 0xDFFF for char in author_reply
    ):
        raise ValidationError({"__all__": ["Ответ должен содержать не более 5000 символов."]})
    return payload["application_id"], payload["match_id"], validated_fields(payload["fields"]), sorted(ids), payload["details"], author_reply.strip()


@require_POST
def submit(request):
    if request.content_type != "application/json":
        return json_content_type_error()
    try:
        values = submission_values(request.body)
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)
    scope = revision_scope(request)
    session_key = scope.revision_draft.session_key if scope else owner_session_key(request)
    result, status = submit_application(session_key, *values, revision_id=scope.pk if scope else None)
    return JsonResponse(result, status=status)
