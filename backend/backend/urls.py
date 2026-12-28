import os

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from applications.author_access import accept_link, prepare_revision
from applications.pages import application_page


def health(request):
    return JsonResponse({"status": "ok"})


admin_url = os.getenv("ADMIN_URL", "admin/")
admin.site.empty_value_display = "—"

urlpatterns = [
    path("", application_page, name="application_page"),
    path("application/access/<str:token>/", accept_link, name="author_link"),
    path("application/revise/<int:approval_id>/", application_page, name="author_revision"),
    path("application/revise/<int:approval_id>/prepare/", prepare_revision, name="author_prepare_revision"),
    path("health/", health),
    path("api/", include("applications.urls")),
    path(admin_url, admin.site.urls),
    path("api/v1/showcase/", include("showcase.urls")),
    path("api/v1/tasks/", include("tasks.urls")),
    path("api/v1/users/", include("users.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
