from django.apps import AppConfig


class ProjectMigrationHistory(AppConfig):
    """Keep previously applied migration keys and cross-app dependencies valid."""

    name = "applications.legacy_project"
    label = "projects"
