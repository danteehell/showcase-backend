from showcase.models import ProjectTheme, ProjectType


def create_project_choices():
    ProjectType.objects.get_or_create(slug="initiative", defaults={"name": "Инициативный"})
    ProjectTheme.objects.get_or_create(slug="it", defaults={"name": "IT"})
    ProjectTheme.objects.get_or_create(slug="design", defaults={"name": "Дизайн"})
