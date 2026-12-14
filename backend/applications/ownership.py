from django.contrib.auth.signals import user_logged_in
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from showcase.models import ProjectApplication


def drafts(user):
    return ProjectApplication.objects.filter(applicant=user, intake_status=ProjectApplication.IntakeStatus.DRAFT).exclude(
        approval__isnull=False
    )


@receiver(user_logged_in)
def claim_guest(sender, request, user, **kwargs):
    if request is None:
        return
    key = request.session.pop("guest_draft_key", None)
    if key:
        guest = ProjectApplication.objects.filter(session_key=key, applicant=None, intake_status=ProjectApplication.IntakeStatus.DRAFT).first()
        if guest:
            ProjectApplication.objects.filter(pk=guest.pk, applicant=None, intake_status=ProjectApplication.IntakeStatus.DRAFT).update(
                applicant=user, session_key=f"claimed:{guest.pk}"
            )


def account_key(request):
    choices = list(drafts(request.user))
    for item in choices:
        if len(choices) == 1 or request.session.get("selected_draft") == item.pk:
            return item.session_key
    if choices:
        raise PermissionDenied
    return f"user:{request.user.pk}"


@require_POST
def choose(request, pk):
    if not request.user.is_authenticated:
        raise PermissionDenied
    request.session["selected_draft"] = get_object_or_404(drafts(request.user), pk=pk).pk
    return redirect("application_page")
