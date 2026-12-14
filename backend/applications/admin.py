from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from .review_plan import PlanForm
from .decision_forms import DecisionForm
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect

from .author_access import send_author_link
from .approval import can_resend_return_link, claim_link_request
from .matching import ContactForm, OrganizationForm
from .approval import Stage, last_decision_id

from .forms import ApplicationFieldsForm
from .intake import SECTIONS
from unfold.admin import ModelAdmin

from .approval import Approval, can_decide, roles, visible_approvals


@admin.register(Approval)
class ApprovalAdmin(ModelAdmin):
    list_display = ("application", "stage", "number", "direction", "head")
    list_filter = ("stage", "direction")
    list_select_related = ("application", "direction", "head")
    search_fields = ("=application__id", "application__title", "author_email")
    actions = None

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
        versions = list(approval.versions.prefetch_related("decisions", "contacts"))
        marker = f"{approval.stage}-{approval.number}-{last_decision_id(approval)}"
        if versions:
            marker += f"-{versions[0].organizations.count()}-{versions[0].contacts.count()}"
        operation = request.POST.get("operation")
        forms = {}
        if can_decide(request.user, approval) and approval.stage == Stage.CPD:
            forms["plan"] = ("Согласовать и направить руководителю", PlanForm)
            forms["contacts"] = ("Сохранить сопоставление людей", ContactForm)
            if versions[0].details.get("partners"):
                forms["organizations"] = ("Подтвердить организации", OrganizationForm)
        if can_decide(request.user, approval) and approval.stage in (Stage.CPD, Stage.DEPARTMENT, Stage.RECTORATE):
            forms["decision"] = ("Записать решение", DecisionForm)
        if request.method == "POST" and (request.POST.get("marker") != marker or operation not in forms):
            return HttpResponse("Обновите карточку заявки.", status=409)
        panels = []
        for key, (label, form_class) in forms.items():
            form = form_class(versions[0], request.POST if operation == key else None)
            if form.is_bound and form.is_valid():
                if key != "plan" or "preview" not in request.POST:
                    try:
                        form.save(request.user)
                    except ValidationError as error:
                        form.add_error(None, error)
                    else:
                        if approval.stage == Stage.CPD and key == "decision" and form.cleaned_data["action"] == "return":
                            approval.refresh_from_db()
                            transaction.on_commit(lambda: notify_author(request, approval))
                        return redirect(request.path)
            panels.append((key, label, form))
        for version in versions:
            version.rows = snapshot_rows(version)
        context = {
            **self.admin_site.each_context(request),
            "title": f"Заявка №{approval.application_id} · {approval.get_stage_display()}",
            "opts": self.model._meta,
            "approval": approval, "resend": resend,
            "versions": versions, "panels": panels, "marker": marker,
        }
        return TemplateResponse(request, "applications/approval.html", context)


def notify_author(request, approval):
    if send_author_link(approval, request):
        messages.success(request, "Письмо отправлено автору.")
    else:
        messages.error(request, "Письмо не отправлено. Проверьте настройки почты и повторите отправку.")


def snapshot_rows(version):
    for key, field in ApplicationFieldsForm.base_fields.items():
        yield field.label, version.fields.get(key)
    for section, form in SECTIONS.items():
        for key, field in form.base_fields.items():
            value = version.details.get(section, {}).get(key)
            if section == "project":
                value = version.catalog.get(key, value)
            if value is not None and value != "":
                if hasattr(field, "choices"):
                    labels = dict(field.widget.choices)
                    if isinstance(value, list):
                        labels = {k: label for _, group in field.choices for k, label in group}
                        value = ", ".join(labels.get(k, k) for k in value)
                    else:
                        value = labels.get(value, value)
                yield field.label, value
