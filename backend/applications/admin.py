from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.http import HttpResponseNotAllowed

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

    def change_view(self, request, object_id, form_url="", extra_context=None):
        approval = get_object_or_404(self.get_queryset(request), pk=object_id)
        if request.method == "POST" and not can_decide(request.user, approval):
            raise PermissionDenied
        if request.method == "POST":
            return HttpResponseNotAllowed(["GET"])
        versions = list(approval.versions.prefetch_related("decisions"))
        for version in versions:
            version.rows = snapshot_rows(version)
        context = {
            **self.admin_site.each_context(request),
            "title": f"Заявка №{approval.application_id} · {approval.get_stage_display()}",
            "opts": self.model._meta,
            "approval": approval,
            "versions": versions,
        }
        return TemplateResponse(request, "applications/approval.html", context)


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

