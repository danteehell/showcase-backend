from django.apps import AppConfig


class ApplicationsConfig(AppConfig):
    name = "applications"
    verbose_name = "Заявки"

    def ready(self):
        from . import ownership  # noqa: F401
