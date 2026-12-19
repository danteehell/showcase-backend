from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .approval import Stage, record_submission
from .ownership import with_applicant_name
from .intake import submission_details
from .llm_operations import Status, expire_running_calls
from showcase.models import ProjectApplication
from .models import Approval
from .profile_catalog import allocation_ids
from .profile_matching import latest_match
from .reviews import can_match_profiles
from .seat_allocation import allocation_state


def submission_state(application):
    version = getattr(application, "submitted_version", None)
    return {
        "application_number": version.approval.application.application_number if version else application.application_number,
        "application": {
            **application.as_draft(),
            "selected_profile_ids": application.selected_profile_ids,
            "submitted_at": application.submitted_at,
        }
    }


@transaction.atomic
def submit_application(session_key, application_id, match_id, fields, selected_profile_ids, details, author_reply="", *, revision_id=None):
    revision = None
    if revision_id:
        revision = Approval.objects.select_for_update().filter(pk=revision_id, revision_draft_id=application_id).first()
        if revision is None:
            return {"error": "Откройте актуальную версию заявки."}, 409

    application = ProjectApplication.objects.select_for_update().filter(pk=application_id, session_key=session_key).first()
    if application is None:
        return {"error": "Заявка не найдена."}, 404

    try:
        details = with_applicant_name(details, application.applicant)
        details = submission_details(details, allow_academic_year=revision and revision.has_academic_year())
    except ValidationError as error:
        return {"errors": error.message_dict}, 400

    known_quotas = allocation_ids()
    quotas = details["quotas"]
    if application.intake_status == ProjectApplication.IntakeStatus.SUBMITTED_BY_AUTHOR and "profile_seats" not in application.details:
        if known_quotas.intersection(quotas):
            selected_profile_ids = sorted(int(key.removeprefix("profile:")) for key in quotas if key.startswith("profile:"))
    else:
        allocation = allocation_state(application.allocation_key, quotas)
        if allocation["errors"]:
            return {"errors": {f"quota-{key}": [message] for key, message in allocation["errors"].items()}}, 400
        details["profile_seats"] = {str(key): count for key, count in allocation["profile_seats"].items()}
        if quotas.keys() <= known_quotas | {"any"} or known_quotas.intersection(quotas):
            selected_profile_ids = sorted(allocation["profile_seats"])

    if application.intake_status == ProjectApplication.IntakeStatus.SUBMITTED_BY_AUTHOR:
        if (
            application.fields == fields
            and application.selected_profile_ids == selected_profile_ids
            and application.details == details
            and getattr(getattr(application, "submitted_version", None), "author_reply", "") == author_reply
        ):
            return submission_state(application), 200
        return {"error": "Заявка уже отправлена."}, 409

    if revision is not None and revision.stage != Stage.RETURNED:
        return {"error": "Заявка сейчас недоступна для доработки."}, 409
    if author_reply and revision is None:
        return {"error": "Ответ на замечания доступен при повторной подаче."}, 400

    if not can_match_profiles(application, fields):
        return {"error": "Завершите проверку текущего текста заявки и разберите правки и вопросы."}, 409

    if match_id is not None:
        matches = (latest_match(application, fields, details["team"]["seats"]), latest_match(application, fields))
        if not any(match and match.pk == match_id for match in matches):
            return {"error": "Подбор относится к другой версии заявки."}, 409

    expire_running_calls(application)
    if application.llm_calls.filter(status=Status.RUNNING).exists():
        return {"error": "Дождитесь завершения проверки или подбора направлений."}, 409

    for name, value in fields.items():
        setattr(application, name, value)
    application.intake_status = ProjectApplication.IntakeStatus.SUBMITTED_BY_AUTHOR
    application.selected_profile_ids = selected_profile_ids
    application.details = details
    application.submitted_at = timezone.now()
    application.save(update_fields=[*fields, "intake_status", "selected_profile_ids", "details", "submitted_at", "updated_at"])
    record_submission(application, revision=revision, author_reply=author_reply)
    return submission_state(application), 200
