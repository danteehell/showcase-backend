from django import forms
from unfold.widgets import UnfoldAdminCheckboxSelectMultipleWidget

from .forms import ApplicationFieldsForm
from .intake import ApplicantForm, LeaderForm, PartnerForm, ProjectForm, SupportForm, quota_catalog
from .review_plan import quota_labels


def support_field():
    return forms.MultipleChoiceField(
        label="Виды поддержки", required=False, choices=SupportForm.base_fields["kinds"].choices,
        widget=UnfoldAdminCheckboxSelectMultipleWidget,
    )


def rows(form, values, keys=None):
    for key in keys or form.base_fields:
        field = form.base_fields[key]
        value = values.get(key)
        if isinstance(field, forms.BooleanField):
            value = {True: "Да", False: "Нет"}.get(value)
        elif isinstance(field, forms.ChoiceField):
            value = dict(field.choices).get(value, value)
        yield field.label, value


def snapshot_sections(version, plan=None, matches=None):
    matches = matches or {}
    details = version.details
    yield "Информация о заявителе", rows(ApplicantForm, details.get("applicant", {})), None, matches.get("applicant")
    project = details.get("project", {})
    fields = ApplicationFieldsForm.base_fields
    description = []
    for key in ("type", "theme"):
        field = ProjectForm.base_fields[key]
        value = version.catalog.get(key) or dict(field.choices).get(project.get(key), project.get(key))
        description.append((field.label, plan[key] if plan else value))
    description.append((fields["title"].label, version.fields.get("title")))
    if plan:
        description.append((ProjectForm.base_fields["duration"].label, plan["duration"]))
    elif project.get("duration") == "academic_year":
        description.append((ProjectForm.base_fields["duration"].label, "Учебный год"))
    else:
        description.extend(rows(ProjectForm, project, ("duration",)))
    description.extend(rows(ApplicationFieldsForm, version.fields, ("relevance", "problem", "goal", "tasks", "result")))
    description.extend(rows(ProjectForm, project, ("budget",)))
    yield "Информация о проекте", description, None, None
    for index, partner in enumerate(details.get("partners", []), 1):
        yield f"Партнёры и заказчики проекта · {index}", rows(PartnerForm, partner), None, matches.get(f"org_{index - 1}")
    leader = details.get("leader", {})
    yield "Руководитель проекта", rows(LeaderForm, leader, ("mode",) if leader.get("mode") == "self" else None), None, matches.get("leader")

    support = details.get("support", {})
    widget = support_field().widget
    choices = widget.render(f"support_{version.pk}", support.get("kinds", []), attrs={
        "disabled": True, "id": f"id_support_{version.pk}",
    })
    yield "Нефинансовая поддержка проекта", [
        ("Варианты поддержки", choices), ("Уточнения", support.get("details")),
    ], None, None

    labels = {row["id"]: row["label"] for row in quota_catalog()}
    labels.update(quota_labels())
    for profile in version.catalog.get("profiles", []):
        labels[f"profile:{profile['id']}"] = f"{profile['faculty']} · {profile['code']} · {profile['name']}"
    team = [("Планируемое количество участников проекта", details.get("team", {}).get("seats"))]
    if plan:
        team = [(field.label, field) for field in (plan["seats"], plan["any"])]
    else:
        team.extend((labels.get(key, key), count) for key, count in details.get("quotas", {}).items())
    yield "Проектная команда", team, plan, None
    yield "Дополнительные комментарии", [("Комментарий автора", details.get("comments", {}).get("text"))], None, None
