from datetime import timedelta
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from .approval_models import ApplicationVersion, Approval, ApprovalDecision, DepartmentMember
from .forms import validated_fields
from .intake import QUOTA_IDS, ProjectForm, submission_details, whole_rubles
from .models import Application
from .reviews import can_match_profiles
from .seat_allocation import allocation_state, quota_counts

Stage = Approval.Stage
Action = ApprovalDecision.Action
GROUPS = {Stage.CPD: "ЦПД", Stage.DEPARTMENT: "Профильное подразделение", Stage.RECTORATE: "Ректорат"}
NEXT_STAGE = {Stage.CPD: Stage.DEPARTMENT, Stage.DEPARTMENT: Stage.RECTORATE, Stage.RECTORATE: Stage.APPROVED}
RETURN_STAGE = {Stage.CPD: Stage.RETURNED, Stage.DEPARTMENT: Stage.CPD, Stage.RECTORATE: Stage.DEPARTMENT}
RETURN_RECIPIENT = {Stage.CPD: "автору", Stage.DEPARTMENT: "ЦПД", Stage.RECTORATE: "профильному подразделению"}
LINK_AGE = timedelta(days=14)


class StaleApproval(Exception):
    pass


def roles(user):
    if not user.is_active:
        return set()
    names = set(user.groups.values_list("name", flat=True))
    return {stage for stage, name in GROUPS.items() if name in names}


def department_ids(user):
    return DepartmentMember.objects.filter(user=user).values_list("department_id", flat=True)


def visible_approvals(user, queryset=None):
    if queryset is None:
        queryset = Approval.objects.all()
    stages = roles(user)
    if Stage.CPD in stages or user.is_superuser and user.is_active:
        return queryset
    access = Q(pk__in=[])
    if Stage.DEPARTMENT in stages:
        access |= Q(department_id__in=department_ids(user))
    if Stage.RECTORATE in stages:
        access |= Q(Exists(ApprovalDecision.objects.filter(
            version__approval_id=OuterRef("pk"), version__number=OuterRef("number"),
            stage=Stage.DEPARTMENT, action=Action.APPROVE,
        )))
    return queryset.filter(access)


def can_decide(user, approval):
    stages = roles(user)
    if approval.stage == Stage.ARCHIVE:
        return Stage.CPD in stages
    if approval.stage not in NEXT_STAGE or approval.stage not in stages:
        return False
    return approval.stage != Stage.DEPARTMENT or department_ids(user).filter(department_id=approval.department_id).exists()


def append_version(approval, application, author_reply=""):
    from .profile_catalog import PROFILES, specialty_map

    project = application.project
    mapping = specialty_map()
    profiles = []
    for item in PROFILES:
        if item["id"] in application.selected_profile_ids:
            specialty = mapping[item["id"]]
            profiles.append({
                "id": item["id"], "name": item["name"], "faculty": item["faculty"],
                "code": item["code"], "specialty": specialty.name if specialty else None,
            })
    project.specialties.set({mapping[i] for i in application.selected_profile_ids if mapping.get(i)})
    approval.number += 1
    version = ApplicationVersion.objects.create(
        approval=approval, source=application, number=approval.number,
        catalog={"type": project.type.name if project.type else "", "theme": project.theme.name if project.theme else "",
                 "profiles": profiles, "allocation_key": application.allocation_key},
        fields=application.fields, details=application.details,
        selected_profile_ids=application.selected_profile_ids, author_reply=author_reply,
        submitted_at=application.submitted_at or application.created_at,
    )
    approval.stage = Stage.CPD
    approval.department = None
    approval.agreed = {}
    approval.save(update_fields=("number", "stage", "department", "agreed"))
    return version


def record_submission(application, *, revision=None, author_reply=""):
    if revision is None:
        revision = Approval.objects.create(
            application=application, author_email=application.details["applicant"]["email"]
        )
    return append_version(revision, application, author_reply)


def current_version(approval):
    return approval.versions.get(number=approval.number)


def initial_parameters(version):
    project = version.details.get("project", {})
    return {
        "type": project.get("type", ""), "theme": project.get("theme", ""),
        "seats": version.details.get("team", {}).get("seats", 25),
    }


def validate_parameters(parameters):
    if parameters is None:
        raise ValidationError("Подтвердите параметры проекта.")
    for name in ("type", "theme"):
        field = ProjectForm.base_fields[name]
        if not parameters[name] or not field.valid_value(parameters[name]):
            raise ValidationError("Выберите тип и тематику проекта.")
    seats = parameters["seats"]
    if type(seats) is not int or not 1 <= seats <= 2**31 - 1:
        raise ValidationError("Укажите положительное число мест.")


def last_decision_id(approval):
    return ApprovalDecision.objects.filter(
        version__approval=approval, version__number=approval.number,
    ).order_by("-pk").values_list("pk", flat=True).first() or 0


@transaction.atomic
def decide(approval_id, user, expected_stage, expected_version, action, *,
           expected_decision_id, reason="", department=None, parameters=None, quotas=None, archive_email=""):
    approval = Approval.objects.select_for_update().select_related("application").get(pk=approval_id)
    if (approval.stage, approval.number) != (expected_stage, expected_version):
        raise StaleApproval("Заявка уже изменилась. Откройте актуальную карточку.")
    if expected_decision_id != last_decision_id(approval):
        raise StaleApproval("Заявка уже изменилась. Откройте актуальную карточку.")
    if not can_decide(user, approval):
        raise PermissionDenied
    previous_stage = approval.stage
    changes = {}
    reason = reason.strip() if action in (Action.RETURN, Action.REJECT) else ""
    if previous_stage == Stage.ARCHIVE and action == Action.ENQUEUE:
        if archive_email and not approval.author_email:
            approval.author_email = archive_email
            approval.save(update_fields=["author_email"])
        version = append_version(approval, approval.application)
    elif previous_stage in NEXT_STAGE and action in (Action.APPROVE, Action.RETURN, Action.REJECT):
        version = current_version(approval)
        if action in (Action.RETURN, Action.REJECT) and not reason:
            raise ValidationError("Укажите причину возврата или отказа.")
        if action == Action.RETURN and previous_stage == Stage.CPD and not approval.author_email:
            raise ValidationError("У архивной заявки отсутствует адрес для связи с автором.")
        if action == Action.APPROVE and previous_stage == Stage.CPD:
            if department is None or not department.active:
                raise ValidationError("Выберите действующее профильное подразделение.")
            validate_parameters(parameters)
            if version.source_id == approval.application_id:
                effective = editable_details(version.details)
                effective["project"].update({key: parameters[key] for key in ("type", "theme")})
                try:
                    validated_fields(version.fields)
                    submission_details(effective)
                except ValidationError as error:
                    raise ValidationError("Заявка не соответствует обязательным требованиям формы. Верните её на доработку.") from error
            previous = initial_parameters(version)
            changes = {
                key: {"before": approval.agreed.get(key, old), "after": parameters[key]}
                for key, old in previous.items() if approval.agreed.get(key, old) != parameters[key]
            }
            agreed = {**approval.agreed, **{key: parameters[key] for key in previous}}
            if quotas is not None:
                if quotas.keys() - QUOTA_IDS:
                    raise ValidationError("В распределении мест есть неизвестные направления.")
                counts, errors = quota_counts(quotas)
                if errors:
                    raise ValidationError("Для квот укажите целое неотрицательное число мест.")
                if sum(counts.values()) != parameters["seats"]:
                    raise ValidationError("Сумма квот должна равняться числу мест.")
                allocation = allocation_state(approval.application.allocation_key, counts)
                if allocation["errors"]:
                    raise ValidationError("Для одной или нескольких квот нет подходящих профилей.")
                old_quotas = approval.agreed.get("quotas", version.details.get("quotas", {}))
                for key in old_quotas.keys() | counts.keys():
                    before, after = int(old_quotas.get(key, 0)), counts.get(key, 0)
                    if before != after:
                        changes[f"quota:{key}"] = {"before": before, "after": after}
                agreed["quotas"] = counts
            approval.department = department
            approval.agreed = agreed
        if action == Action.RETURN:
            approval.stage = RETURN_STAGE[previous_stage]
            if approval.stage == Stage.RETURNED:
                approval.revision_draft = None
        elif action == Action.REJECT:
            approval.stage = Stage.REJECTED
        else:
            approval.stage = NEXT_STAGE[previous_stage]
        approval.save(update_fields=("stage", "department", "agreed", "revision_draft"))
    else:
        raise ValidationError("Действие недоступно на этом этапе.")

    return ApprovalDecision.objects.create(
        version=version, stage=previous_stage, action=action, actor=user, actor_name=user.get_username(),
        reason=reason, department=approval.department, changes=changes,
    )


def editable_details(details):
    details = details.copy()
    project = details.get("project", {})
    details["project"] = {**project, "budget": str(whole_rubles(project.get("budget")))}
    details["team"] = {**details.get("team", {}), "seats": str(details.get("team", {}).get("seats", 25))}
    details["quotas"] = {key: str(value) for key, value in details.get("quotas", {}).items()}
    return details


@transaction.atomic
def start_revision(approval_id, *, expected_version):
    approval = Approval.objects.select_for_update().get(pk=approval_id)
    if approval.stage != Stage.RETURNED or approval.number != expected_version:
        raise StaleApproval("Заявка сейчас недоступна для доработки.")
    if approval.revision_draft_id:
        return approval.revision_draft
    version = current_version(approval)
    draft = Application.objects.create(
        session_key=uuid4().hex, **version.fields, details=editable_details(version.details),
        selected_profile_ids=version.selected_profile_ids,
        editing_session=version.source.editing_session if can_match_profiles(version.source, version.fields) else {},
    )
    approval.revision_draft = draft
    approval.save(update_fields=("revision_draft",))
    return draft


def can_resend_return_link(user, approval):
    if approval.stage != Stage.RETURNED or not approval.author_email:
        return False
    stages = roles(user)
    if Stage.CPD in stages:
        return True
    if Stage.DEPARTMENT in stages and not department_ids(user).filter(department_id=approval.department_id).exists():
        stages.discard(Stage.DEPARTMENT)
    return ApprovalDecision.objects.filter(
        pk=last_decision_id(approval), action=Action.RETURN, stage__in=stages,
    ).exists()


def claim_link_request(approval_id, email, *, now=None):
    now = now or timezone.now()
    return Approval.objects.filter(pk=approval_id, author_email__iexact=email).exclude(author_email="").filter(
        Q(link_requested_at__isnull=True) | Q(link_requested_at__lte=now - timedelta(minutes=5))
    ).update(link_requested_at=now)
