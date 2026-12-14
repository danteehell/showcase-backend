import logging

from django import forms
from django.conf import settings
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .approval import LINK_AGE, Stage, StaleApproval, claim_link_request, start_revision
from .approval_models import Approval, ApprovalDecision
from showcase.models import ProjectApplication

logger = logging.getLogger(__name__)
SALT = "application-author-link"
GRANTS = "application_author_grants"


def sign_link(approval):
    return signing.dumps([approval.pk, approval.number], salt=SALT)


def read_link(token):
    try:
        payload = signing.loads(token, salt=SALT, max_age=LINK_AGE)
    except signing.BadSignature:
        return None
    if type(payload) is int:
        # Old links for the first version remain usable until the first resubmission.
        return payload, 1
    if isinstance(payload, list) and len(payload) == 2 and all(type(value) is int for value in payload):
        return tuple(payload)
    return None


def granted_version(request, approval_id):
    token = request.session.get(GRANTS, {}).get(str(approval_id), "")
    grant = read_link(token)
    if grant and grant[0] == approval_id:
        return grant[1]
    return None


def has_access(request, approval):
    return (
        request.user.is_authenticated and approval.application.applicant_id == request.user.pk
    ) or granted_version(request, approval.pk) == approval.number


def revision_scope(request):
    value = request.headers.get("X-Application-Revision")
    if value is None:
        return None
    if not value.isascii() or not value.isdecimal() or len(value) > 18:
        raise PermissionDenied
    approval_id = int(value)
    version = granted_version(request, approval_id)
    approval = Approval.objects.filter(
        pk=approval_id, revision_draft__isnull=False
    ).select_related("application", "revision_draft").first()
    if approval is None:
        raise PermissionDenied
    if request.user.is_authenticated and approval.application.applicant_id == request.user.pk:
        if approval.stage == Stage.RETURNED or request.resolver_match.url_name == "submit":
            return approval
    if version is None:
        raise PermissionDenied
    if approval.stage == Stage.RETURNED and approval.number == version:
        return approval
    # Let a browser retry a completed submission if its response was lost.
    if (
        request.resolver_match.url_name == "submit"
        and approval.number == version + 1
        and approval.revision_draft.intake_status == ProjectApplication.IntakeStatus.SUBMITTED_BY_AUTHOR
    ):
        return approval
    raise PermissionDenied


def send_author_link(approval, request):
    if not approval.author_email:
        return False
    try:
        path = reverse("author_link", args=(sign_link(approval),))
        origin = settings.APPLICATION_PUBLIC_URL.rstrip("/")
        url = f"{origin}{path}" if origin else request.build_absolute_uri(path)
        version = approval.versions.filter(number=approval.number).first()
        title = version.fields["title"] if version else approval.application.title
        body = render_to_string("applications/author_email.txt", {
            "title": title,
            "number": approval.application.application_number,
            "returned": approval.stage == Stage.RETURNED,
            "url": url,
            "days": LINK_AGE.days,
        }).strip()
        return bool(send_mail(
            f"Проектная заявка №{approval.application.application_number}", body,
            settings.DEFAULT_FROM_EMAIL, [approval.author_email],
        ))
    except Exception:
        logger.exception("Не удалось отправить ссылку для заявки %s", approval.application.application_number)
        return False


class LinkRequestForm(forms.Form):
    number = forms.IntegerField(label="Номер заявки", min_value=1, max_value=2**63 - 1)
    email = forms.EmailField(label="E-mail из заявки")


@never_cache
@require_http_methods(["GET", "POST"])
def request_link(request):
    form = LinkRequestForm(request.POST if request.method == "POST" else None, initial={"number": request.GET.get("number")})
    sent = False
    if request.method == "POST" and form.is_valid():
        from django.db.models import Q

        number = form.cleaned_data["number"]
        approval = Approval.objects.filter(
            Q(application__legacy_number=number) |
            Q(application_id=number, application__legacy_number__isnull=True)
        ).first()
        if approval and claim_link_request(approval.pk, form.cleaned_data["email"]):
            send_author_link(approval, request)
        sent = True
    return render(request, "applications/author_status.html", {"form": form, "sent": sent})


@never_cache
@require_GET
def accept_link(request, token):
    grant = read_link(token)
    if not grant:
        return redirect("author_request_link")
    approval_id, version = grant
    approval = Approval.objects.filter(pk=approval_id, number=version).first()
    if not approval:
        return redirect("author_request_link")
    grants = {
        key: value for key, value in request.session.get(GRANTS, {}).items()
        if read_link(value) is not None
    }
    request.session[GRANTS] = {**grants, str(approval_id): token}
    destination = "author_revision" if approval.stage == Stage.RETURNED else "author_status"
    response = redirect(destination, approval_id=approval_id)
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@never_cache
@require_POST
def prepare_revision(request, approval_id):
    version = granted_version(request, approval_id)
    if request.user.is_authenticated:
        owned = Approval.objects.filter(pk=approval_id, application__applicant=request.user).first()
        if owned:
            version = owned.number
    if version is None or not Approval.objects.filter(pk=approval_id, number=version).exists():
        return JsonResponse({"error": "Откройте действующую ссылку на заявку из письма."}, status=403)
    try:
        start_revision(approval_id, expected_version=version)
    except StaleApproval as error:
        return JsonResponse({"error": str(error)}, status=409)
    return JsonResponse({"ready": True})


@never_cache
@require_GET
def author_status(request, approval_id):
    approval = Approval.objects.select_related("application").filter(pk=approval_id).first()
    if not approval or not has_access(request, approval):
        return redirect("author_request_link")
    decision = None
    if approval.stage in (Stage.RETURNED, Stage.REJECTED):
        action = ApprovalDecision.Action.RETURN if approval.stage == Stage.RETURNED else ApprovalDecision.Action.REJECT
        decision = ApprovalDecision.objects.filter(
            version__approval=approval, version__number=approval.number, action=action,
        ).last()
    version = approval.versions.filter(number=approval.number).first()
    return render(request, "applications/author_status.html", {
        "approval": approval, "decision": decision, "can_revise": approval.stage == Stage.RETURNED,
        "application_title": version.fields["title"] if version else approval.application.title,
    })
