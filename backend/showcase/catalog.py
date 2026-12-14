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


def intake_values(details):
    from .models import ProjectApplication

    applicant = details.get("applicant", {})
    parameters = details.get("project", {})
    budget = str(parameters.get("budget", "")).strip()
    support = details.get("support", {})
    return dict(
        first_name=applicant.get("name", ""),
        workplace=applicant.get("workplace", ""),
        contact_email=applicant.get("email", ""),
        phone=applicant.get("phone", ""),
        type=directory("type").get(parameters.get("type")),
        theme=directory("theme").get(parameters.get("theme")),
        preliminary_budget=int(budget) if budget.isdecimal() and int(budget) <= 10**12 else None,
        duration=ProjectApplication.Duration.ONE_SEMESTER if parameters.get("duration") == "semester" else "",
        support_kinds=support.get("kinds", []),
        support_details=support.get("details", ""),
    )


def apply_plan(application, plan):
    application.type = directory("type")[plan["type"]]
    application.theme = directory("theme")[plan["theme"]]
    application.duration = plan["duration"]
    application.save(update_fields=["type", "theme", "duration", "updated_at"])
    application.specialties.set(plan["specialties"])
