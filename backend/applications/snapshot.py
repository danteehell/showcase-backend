from django import forms
from unfold.widgets import UnfoldAdminCheckboxSelectMultipleWidget

from .forms import ApplicationFieldsForm
from .intake import ApplicantForm, LeaderForm, PartnerForm, ProjectForm, SupportForm, QUOTA_ROWS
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


def snapshot_sections(version):
    details = version.details
    yield "Информация о заявителе", rows(ApplicantForm, details.get("applicant", {}))
    project = details.get("project", {})
    fields = ApplicationFieldsForm.base_fields
    description = []
    for key in ("type", "theme"):
        field = ProjectForm.base_fields[key]
        value = version.catalog.get(key) or dict(field.choices).get(project.get(key), project.get(key))
        description.append((field.label, value))
    description.append((fields["title"].label, version.fields.get("title")))
    description.extend(rows(ProjectForm, project, ("duration",)))
    description.extend(rows(ApplicationFieldsForm, version.fields, ("relevance", "problem", "goal", "tasks", "result")))
    description.extend(rows(ProjectForm, project, ("budget",)))
    yield "Информация о проекте", description
    for index, partner in enumerate(details.get("partners", []), 1):
        yield f"Партнёры и заказчики проекта · {index}", rows(PartnerForm, partner)
    leader = details.get("leader", {})
    yield "Руководитель проекта", rows(LeaderForm, leader, ("mode",) if leader.get("mode") == "self" else None)

    support = details.get("support", {})
    widget = support_field().widget
    choices = widget.render(f"support_{version.pk}", support.get("kinds", []), attrs={
        "disabled": True, "id": f"id_support_{version.pk}",
    })
    yield "Нефинансовая поддержка проекта", [
        ("Варианты поддержки", choices), ("Уточнения", support.get("details")),
    ]

    labels = {row["id"]: row["label"] for row in QUOTA_ROWS}
    labels.update(quota_labels())
    for profile in version.catalog.get("profiles", []):
        labels[f"profile:{profile['id']}"] = f"{profile['faculty']} · {profile['code']} · {profile['name']}"
    team = [("Планируемое количество участников проекта", details.get("team", {}).get("seats"))]
    team.extend((labels.get(key, key), count) for key, count in details.get("quotas", {}).items())
    yield "Проектная команда", team
    if details.get("profile_seats"):
        yield "Распределение по профилям", [
            (labels.get(f"profile:{key}", key), count) for key, count in details["profile_seats"].items()
        ]
    yield "Дополнительные комментарии", [("Комментарий автора", details.get("comments", {}).get("text"))]
