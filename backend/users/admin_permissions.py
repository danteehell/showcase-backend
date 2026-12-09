def is_admin_user(request):
    user = getattr(request, "user", None)
    return bool(
        user
        and user.is_authenticated
        and user.is_admin()
    )


def is_curator_user(request):
    user = getattr(request, "user", None)
    return bool(
        user
        and user.is_authenticated
        and user.is_curator()
        and not user.is_admin()
    )


def is_admin_or_curator_user(request):
    return is_admin_user(request) or is_curator_user(request)


class AdminOnlyMixin:
    """Разрешает доступ к модели только ADMIN и суперпользователю."""

    def has_module_permission(self, request):
        return is_admin_user(request)

    def has_view_permission(self, request, obj=None):
        return is_admin_user(request)

    def has_add_permission(self, request):
        return is_admin_user(request)

    def has_change_permission(self, request, obj=None):
        return is_admin_user(request)

    def has_delete_permission(self, request, obj=None):
        return is_admin_user(request)
