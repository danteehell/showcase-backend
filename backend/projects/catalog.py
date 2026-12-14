from showcase.models import FilterOption

CATEGORIES = {"type": "Тип", "theme": "Тематика"}
LEGACY_KEYS = {
    "Научный": "scientific", "Индустриальный": "industrial", "Инициативный": "initiative",
    "Стратегический": "strategic", "IT": "it", "Дизайн": "design", "Мультимедиа": "multimedia",
    "Соцтех": "social", "Стратегические проекты": "strategy", "Технология": "technology",
    "Транспорт": "transport", "Урбанистика": "urban", "Химбиотех": "chem",
}


def directory(field):
    entries = FilterOption.objects.filter(
        category__name=CATEGORIES[field], category__is_active=True, is_active=True
    ).order_by("pk")
    return {LEGACY_KEYS.get(item.name, str(item.pk)): item for item in entries}


def options(field):
    return {key: item.name for key, item in directory(field).items()}
