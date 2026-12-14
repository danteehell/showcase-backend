from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from unfold.admin import ModelAdmin

from .approval import Approval, can_decide, roles, visible_approvals


@admin.register(Approval)
class ApprovalAdmin(ModelAdmin):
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
        return super().change_view(request, object_id, form_url, extra_context)
