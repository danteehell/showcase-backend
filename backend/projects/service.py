"""Project writes shared by intake and review."""
from .catalog import directory
from .models import Project


def save_intake(project_id, fields, details):
    description = dict(fields)
    description["expected_result"] = description.pop("result")
    parameters = details.get("project", {})
    budget = str(parameters.get("budget", "")).strip()
    support = details.get("support", {})
    description.update(
        type=directory("type").get(parameters.get("type")),
        theme=directory("theme").get(parameters.get("theme")),
        preliminary_budget=int(budget) if budget.isdecimal() and int(budget) <= 10**12 else None,
        duration=Project.Duration.ONE_SEMESTER if parameters.get("duration") == "semester" else "",
        support_kinds=support.get("kinds", []),
        support_details=support.get("details", ""),
    )
    if project_id is None:
        return Project.objects.create(**description)
    project = Project.objects.select_for_update().get(pk=project_id, is_published=False)
    for name, value in description.items():
        setattr(project, name, value)
    project.save(update_fields=[*description, "updated_at"])
    return project


def set_organizations(project, links):
    for item in project.organizations.all():
        if (item.partner_id, item.role) not in links:
            item.delete()
    for partner_id, role in sorted(links):
        project.organizations.get_or_create(partner_id=partner_id, role=role)


def apply_plan(project, plan):
    project.type = directory("type")[plan["type"]]
    project.theme = directory("theme")[plan["theme"]]
    project.duration = plan["duration"]
    project.save(update_fields=["type", "theme", "duration", "updated_at"])
    project.specialties.set(plan["specialties"])
