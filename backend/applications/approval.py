from datetime import timedelta
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from .models import ApplicationVersion, Approval, ApprovalDecision
from .intake import whole_rubles
from showcase.models import ProjectApplication
from showcase.project_creation import create_project_from_application
from users.models import User
from .matching import confirmed_matches
from .reviews import can_match_profiles

Stage = Approval.Stage
Action = ApprovalDecision.Action
NEXT_STAGE = {Stage.CPD: Stage.DEPARTMENT, Stage.DEPARTMENT: Stage.RECTORATE, Stage.RECTORATE: Stage.APPROVED}
RETURN_STAGE = {Stage.CPD: Stage.RETURNED, Stage.DEPARTMENT: Stage.CPD, Stage.RECTORATE: Stage.DEPARTMENT}
RETURN_RECIPIENT = {Stage.CPD: "автору", Stage.DEPARTMENT: "ЦПД", Stage.RECTORATE: "профильному подразделению"}
LINK_AGE = timedelta(days=14)


class StaleApproval(Exception):
    pass


def roles(user):
    if not user.is_authenticated or not user.is_active or not user.is_staff:
        return set()
    if user.is_admin():
        return {Stage.CPD}
    if user.is_direction_head():
        return {Stage.DEPARTMENT}
    if user.role == user.Roles.RECTOR:
        return {Stage.RECTORATE}
    return set()


def visible_approvals(user, queryset=None):
    if queryset is None:
        queryset = Approval.objects.all()
    stages = roles(user)
    if Stage.CPD in stages:
        return queryset
    access = Q(pk__in=[])
    if Stage.DEPARTMENT in stages:
        access |= Q(head_id=user.pk)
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
    return approval.stage != Stage.DEPARTMENT or approval.head_id == user.pk


def append_version(approval, application, author_reply="", *, original=None):
    from .profile_catalog import profiles as catalog_profiles

    selected = catalog_profiles().filter(pk__in=application.selected_profile_ids)
    profiles = [
        {
            "id": item.pk, "name": item.name, "faculty": item.faculty.abbreviation,
            "code": item.specialty.code, "specialty": item.specialty.name,
        }
        for item in selected
    ]
    if original is None:
        application.specialties.set({item.specialty_id for item in selected})
    approval.number += 1
    version = ApplicationVersion.objects.create(
        approval=approval, source=application, number=approval.number,
        catalog={"type": application.type.name if application.type else "", "theme": application.theme.name if application.theme else "",
                 "profiles": profiles, "allocation_key": application.allocation_key},
        author_version_id=(original.author_version_id or original.pk) if original else None,
        fields=original.fields if original else application.fields, details=application.details,
        selected_profile_ids=application.selected_profile_ids, author_reply=author_reply,
        submitted_at=timezone.now() if original else (application.submitted_at or application.created_at),
    )
    return version


def begin_review(approval, application, author_reply=""):
    version = append_version(approval, application, author_reply)
    approval.stage = Stage.CPD
    approval.department = None
    approval.direction = None
    approval.head = None
    approval.agreed = {}
    approval.save(update_fields=("number", "stage", "department", "direction", "head", "agreed"))
    return version


def record_submission(application, *, revision=None, author_reply=""):
    if revision is None:
        revision = Approval.objects.create(
            application=application, author_email=application.details["applicant"]["email"]
        )
    return begin_review(revision, application, author_reply)


def current_version(approval):
    return approval.versions.get(number=approval.number)


def initial_parameters(version):
    project = version.details.get("project", {})
    return {
        "type": project.get("type", ""), "theme": project.get("theme", ""),
        "seats": version.details.get("team", {}).get("seats", 25),
    }


def last_decision_id(approval):
    return ApprovalDecision.objects.filter(
        version__approval=approval, version__number=approval.number,
    ).order_by("-pk").values_list("pk", flat=True).first() or 0


def create_approved_project(application, version):
    people, partners = confirmed_matches(version)
    mode = version.details.get("leader", {}).get("mode")
    target = {"self": "applicant", "candidate": "leader"}.get(mode)
    curator = User.objects.filter(pk=people.get(target), role=User.Roles.CURATOR, is_active=True).first()
    organizations = []
    for index, row in enumerate(version.details.get("partners", [])):
        if index not in partners:
            raise ValidationError("Верните заявку для сопоставления организаций.")
        organizations.append((partners[index], row["kind"]))
    return create_project_from_application(
        application, applicant_id=people.get("applicant") or application.applicant_id,
        curator=curator, organizations=organizations,
    )


@transaction.atomic
def decide(approval_id, user, expected_stage, expected_version, action, *,
           expected_decision_id, reason="", parameters=None, archive_email=""):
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
        version = begin_review(approval, approval.application)
    elif previous_stage in NEXT_STAGE and action in (Action.APPROVE, Action.RETURN, Action.REJECT):
        version = current_version(approval)
        if action in (Action.RETURN, Action.REJECT) and not reason:
            raise ValidationError("Укажите причину возврата или отказа.")
        if action == Action.RETURN and previous_stage == Stage.CPD and not approval.author_email:
            raise ValidationError("У архивной заявки отсутствует адрес для связи с автором.")
        if action == Action.APPROVE and previous_stage == Stage.CPD:
            from .review_plan import confirm_plan
            changes = confirm_plan(approval, version, parameters)
            if any(key in changes for key in ("type", "theme", "duration", "seats", "quotas")):
                version = append_version(approval, approval.application, original=version)
        if action == Action.RETURN:
            approval.stage = RETURN_STAGE[previous_stage]
            if approval.stage == Stage.RETURNED:
                approval.revision_draft = None
        elif action == Action.REJECT:
            approval.stage = Stage.REJECTED
        else:
            approval.stage = NEXT_STAGE[previous_stage]
        if approval.stage in (Stage.APPROVED, Stage.REJECTED):
            item = approval.application
            if approval.stage == Stage.REJECTED:
                item.status = item.Status.REJECTED
                item.rejection_reason_choice = item.RejectionReason.OTHER
                item.rejection_reason_text = reason
            else:
                item.project = create_approved_project(item, version)
                item.status = item.Status.APPROVED
            item.save(update_fields=["project", "status", "rejection_reason_choice", "rejection_reason_text", "updated_at"])
        approval.save(update_fields=("number", "stage", "direction", "head", "agreed", "revision_draft"))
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
    draft = approval.application
    draft.session_key = uuid4().hex
    draft.intake_status = ProjectApplication.IntakeStatus.DRAFT
    draft.submitted_at = None
    draft.details = editable_details(version.details)
    if not can_match_profiles(draft, version.fields):
        draft.editing_session = {}
    for name, value in version.fields.items():
        setattr(draft, name, value)
    draft.save()
    approval.revision_draft = draft
    approval.save(update_fields=("revision_draft",))
    return draft


def can_resend_return_link(user, approval):
    if approval.stage != Stage.RETURNED or not approval.author_email:
        return False
    stages = roles(user)
    if Stage.CPD in stages:
        return True
    if Stage.DEPARTMENT in stages and not approval.head_id == user.pk:
        stages.discard(Stage.DEPARTMENT)
    return ApprovalDecision.objects.filter(
        pk=last_decision_id(approval), action=Action.RETURN, stage__in=stages,
    ).exists()


def claim_link_request(approval_id, email, *, now=None):
    now = now or timezone.now()
    return Approval.objects.filter(pk=approval_id, author_email__iexact=email).exclude(author_email="").filter(
        Q(link_requested_at__isnull=True) | Q(link_requested_at__lte=now - timedelta(minutes=5))
    ).update(link_requested_at=now)
