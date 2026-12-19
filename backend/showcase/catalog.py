from django.apps import apps


CATEGORIES = {
    "type": "showcase.ProjectType",
    "theme": "showcase.ProjectTheme",
}

LEGACY_KEYS = {
    "Научный": "scientific", "Индустриальный": "industrial", "Инициативный": "initiative",
    "Стратегический": "strategic", "IT": "it", "Дизайн": "design", "Мультимедиа": "multimedia",
    "Соцтех": "social", "Стратегические проекты": "strategy", "Технология": "technology",
    "Транспорт": "transport", "Урбанистика": "urban", "Химбиотех": "chem",
}


def _lookup_model(field):
    return apps.get_model(CATEGORIES[field])


def _key(item):
    return item.slug or LEGACY_KEYS.get(item.name, str(item.pk))


def directory(field):
    entries = _lookup_model(field).objects.filter(is_active=True).order_by("pk")
    return {_key(item): item for item in entries}


def options(field):
    return {key: item.name for key, item in directory(field).items()}


def intake_values(details):
    from .models import ProjectApplication

    applicant = details.get("applicant", {})
    parameters = details.get("project", {})
    budget = str(parameters.get("budget", "")).strip()
    support = details.get("support", {})
    durations = {
        "semester": ProjectApplication.Duration.ONE_SEMESTER,
        "academic_year": ProjectApplication.Duration.ACADEMIC_YEAR,
    }
    return dict(
        first_name=applicant.get("name", ""),
        workplace=applicant.get("workplace", ""),
        contact_email=applicant.get("email", ""),
        phone=applicant.get("phone", ""),
        type=directory("type").get(parameters.get("type")),
        theme=directory("theme").get(parameters.get("theme")),
        preliminary_budget=int(budget) if budget.isdecimal() and int(budget) <= 10**12 else None,
        duration=durations.get(parameters.get("duration"), ""),
        support_kinds=support.get("kinds", []),
        support_details=support.get("details", ""),
    )


def apply_plan(application, plan, details):
    project = {
        **details.get("project", {}),
        "type": plan["type"], "theme": plan["theme"],
        "duration": "semester" if plan["duration"] == "one_semester" else plan["duration"],
    }
    application.details = {
        **details, "project": project,
        "team": {**details.get("team", {}), "seats": plan["seats"]},
        "quotas": plan["quotas"], "profile_seats": plan["profile_seats"],
    }
    application.selected_profile_ids = sorted(plan["profile_seats"])
    application.type = directory("type")[plan["type"]]
    application.theme = directory("theme")[plan["theme"]]
    application.duration = plan["duration"]
    application.save(update_fields=["details", "selected_profile_ids", "type", "theme", "duration", "updated_at"])
    application.specialties.set(plan["specialties"])