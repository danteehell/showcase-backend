import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from showcase.models import ProjectTheme, ProjectType


PROJECT_TYPES = [
    ("scientific", "Научный"),
    ("industrial", "Индустриальный"),
    ("initiative", "Инициативный"),
    ("strategic", "Стратегический"),
]

PROJECT_THEMES = [
    ("it", "IT"),
    ("design", "Дизайн"),
    ("multimedia", "Мультимедиа"),
    ("social", "Соцтех"),
    ("strategy", "Стратегические проекты"),
    ("technology", "Технология"),
    ("transport", "Транспорт"),
    ("urban", "Урбанистика"),
    ("chem", "Химбиотех"),
]


def seed_catalog():
    for model, entries in (
        (ProjectType, PROJECT_TYPES),
        (ProjectTheme, PROJECT_THEMES),
    ):
        for sort_order, (slug, name) in enumerate(entries, start=1):
            model.objects.update_or_create(
                slug=slug,
                defaults={
                    "name": name,
                    "is_active": True,
                    "is_visible_in_filter": True,
                    "sort_order": sort_order,
                },
            )

    print(f"Типов проектов: {ProjectType.objects.count()}")
    print(f"Тематик проектов: {ProjectTheme.objects.count()}")


if __name__ == "__main__":
    seed_catalog()
