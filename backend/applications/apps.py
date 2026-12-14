from django.apps import AppConfig


class ApplicationsConfig(AppConfig):
    name = "applications"
    verbose_name = "Заявки"

    def ready(self):
        from django.contrib.auth.signals import user_logged_in

        from .ownership import claim_guest

        user_logged_in.connect(claim_guest)
