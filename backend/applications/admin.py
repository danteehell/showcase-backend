from functools import partial

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models.functions import Coalesce
from django.forms import Media
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from unfold.admin import ModelAdmin

from .approval import (
    Action, Stage, can_decide, can_resend_return_link, claim_link_request,
    last_decision_id, roles, visible_approvals,
)
from .author_access import send_author_link
from .decision_forms import DecisionForm, decision_labels
from .matching import matching_panels
from .models import Approval
from .review_plan import PlanForm, head_label
from .snapshot import snapshot_sections


def attach_recipients(versions):
    # Older decisions recorded the head only when the assignment changed.
    recipient = None
    for version in reversed(versions):
        if not version.author_version_id:
            recipient = None
        for decision in version.decisions.all():
            if decision.stage == Stage.CPD and decision.action == Action.APPROVE:
                assignment = decision.changes.get("Руководитель направления", {})
                recipient = decision.changes.get("recipient") or assignment.get("after") or recipient
                decision.recipient = recipient


def approval_marker(approval, version):
    marker = f"{approval.stage}-{approval.number}-{last_decision_id(approval)}"
    if version:
        marker += f"-{version.organizations.count()}-{version.contacts.count()}"
    return marker


@admin.register(Approval)
class ApprovalAdmin(ModelAdmin):
    list_display = ("application_number", "project_title", "stage", "number", "assigned_head")
    list_display_links = ("application_number", "project_title")
    list_filter = ("stage",)
    list_select_related = ("application", "head")
    search_fields = ("=application__id", "=application__legacy_number", "application__title", "author_email")
    actions = None

    @admin.display(description="ID", ordering=Coalesce("application__legacy_number", "application__id"))
    def application_number(self, obj):
        return obj.application.application_number

    @admin.display(description="Название проекта", ordering="application__title")
    def project_title(self, obj):
        return obj.application.title

    @admin.display(description="Руководитель направления", ordering="head__last_name")
    def assigned_head(self, obj):
        return head_label(obj.head) if obj.head else None

    def has_module_permission(self, request):
        return bool(roles(request.user))

    def get_queryset(self, request):
        return visible_approvals(request.user, super().get_queryset(request))

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request) and (
            obj is None or self.get_queryset(request).filter(pk=obj.pk).exists()
        )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @transaction.atomic
    def change_view(self, request, object_id, form_url="", extra_context=None):
        cases = self.get_queryset(request)
        if request.method == "POST":
            cases = cases.select_for_update()
        approval = get_object_or_404(cases, pk=object_id)
        resend = can_resend_return_link(request.user, approval)
        if request.method == "POST" and request.POST.get("operation") == "resend":
            if not resend or request.POST.get("version") != str(approval.number):
                raise PermissionDenied
            if claim_link_request(approval.pk, approval.author_email):
                transaction.on_commit(lambda: notify_author(request, approval))
            else:
                messages.warning(request, "Повторный запрос доступен через пять минут.")
            return redirect(request.path)
        if request.method == "POST" and not can_decide(request.user, approval):
            raise PermissionDenied
        versions = list(approval.versions.select_related("author_version").prefetch_related("decisions", "contacts", "organizations"))
        marker = approval_marker(approval, versions[0] if versions else None)
        operation = request.POST.get("operation")
        forms = {}
        actions = []
        selected = None
        if can_decide(request.user, approval) and approval.stage in (Stage.CPD, Stage.DEPARTMENT, Stage.RECTORATE):
            labels = decision_labels(approval.stage)
            actions = list(labels)
            choice = request.GET.get("decision")
            if operation in ("decision", "plan"):
                choice = request.POST.get("action") if operation == "decision" else Action.APPROVE
            selected = next((action for action in actions if action == choice), None)
            if approval.stage == Stage.CPD:
                for key, factory in matching_panels(versions[0]):
                    forms[key] = ("Привязать", factory)
            if approval.stage == Stage.CPD and selected in (None, Action.APPROVE):
                forms["plan"] = (labels[Action.APPROVE], PlanForm)
            elif selected:
                forms["decision"] = (labels[selected], partial(DecisionForm, selected=selected))
        if request.method == "POST" and (request.POST.get("marker") != marker or operation not in forms):
            return HttpResponse("Обновите карточку заявки.", status=409)
        panels = []
        for key, (label, form_class) in forms.items():
            form = form_class(versions[0], request.POST if operation == key else None)
            if form.is_bound and form.is_valid():
                if key != "plan" or "preview" not in request.POST:
                    try:
                        result = form.save(request.user)
                    except ValidationError as error:
                        form.add_error(None, error)
                    else:
                        if approval.stage == Stage.CPD and key == "decision" and form.cleaned_data["action"] == "return":
                            approval.refresh_from_db()
                            transaction.on_commit(lambda: notify_author(request, approval))
                        if key not in ("decision", "plan"):
                            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                                version = versions[0]
                                version.refresh_from_db()
                                return JsonResponse({"marker": approval_marker(approval, version), "created": result})
                            return redirect(f"{request.get_full_path()}#match-{key}")
                        return redirect(request.path)
            if form.errors and request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"error": " ".join(msg for errors in form.errors.values() for msg in errors)}, status=400)
            panels.append((key, label, form))
        plan = next((form for key, _, form in panels if key == "plan"), None)
        matches = {key: form for key, _, form in panels if hasattr(form, "confirmed")}
        attach_recipients(versions)
        for index, version in enumerate(versions):
            version.sections = snapshot_sections(version, plan, matches) if index == 0 else snapshot_sections(version)
        context = {
            **self.admin_site.each_context(request),
            "title": f"Заявка №{approval.application.application_number} · {approval.get_stage_display()}",
            "opts": self.model._meta,
            "approval": approval, "resend": resend,
            "matches": matches, "actions": actions, "selected": selected, "plan": plan,
            "panel_media": sum((form.media for _, _, form in panels), Media()),
            "versions": versions, "panels": panels, "marker": marker,
        }
        return TemplateResponse(request, "applications/approval.html", context)


def notify_author(request, approval):
    if send_author_link(approval, request):
        messages.success(request, "Письмо отправлено автору.")
    else:
        messages.error(request, "Письмо не отправлено. Проверьте настройки почты и повторите отправку.")
