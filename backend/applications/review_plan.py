from django import forms
from django.core.exceptions import ValidationError
from unfold.widgets import (
    UnfoldAdminSelect2Widget, UnfoldAdminIntegerFieldWidget, UnfoldAdminSelectWidget, UnfoldAdminSelect2MultipleWidget,
)

from showcase.models import ProjectApplication
from showcase.catalog import apply_plan
from users.models import Specialty, User

from .approval import Action, Stage, decide, initial_parameters, last_decision_id
from .intake import type_choices, theme_choices
from .matching import matching_complete
from .profile_catalog import faculties_with_specialties, specialty_map
from .seat_allocation import allocation_state


def quota_labels():
    yield "any", "Любые специальности"
    for faculty in faculties_with_specialties():
        for specialty in faculty["specialties"]:
            prefix = f"{faculty['code']} · {specialty['code']}"
            yield specialty["quota_id"], f"{prefix} · {specialty['name']}"
            for profile in specialty["profiles"]:
                yield profile["quota_id"], f"{prefix} · №{profile['id']} · {profile['name']}"


def direction_heads():
    return User.objects.filter(role=User.Roles.DIRECTION_HEAD, is_active=True, is_staff=True)


def head_label(user):
    name = " ".join(filter(None, (user.last_name, user.first_name, user.middle_name)))
    return f"{name} · {user.email}" if name else user.email


class PlanForm(forms.Form):
    type = forms.ChoiceField(label="Тип", choices=type_choices, widget=UnfoldAdminSelectWidget)
    theme = forms.ChoiceField(label="Тематика", choices=theme_choices, widget=UnfoldAdminSelectWidget)
    duration = forms.ChoiceField(label="Срок", choices=ProjectApplication.Duration.choices, widget=UnfoldAdminSelectWidget)
    specialties = forms.ModelMultipleChoiceField(
        label="Направления участия", queryset=Specialty.objects.all(), widget=UnfoldAdminSelect2MultipleWidget,
    )
    head = forms.ModelChoiceField(
        label="Руководитель направления", queryset=direction_heads().order_by("last_name", "first_name", "email"),
        empty_label="Выберите руководителя", widget=UnfoldAdminSelect2Widget,
        error_messages={"invalid_choice": "Выберите действующего руководителя направления."},
    )
    seats = forms.IntegerField(label="Всего мест", min_value=1, max_value=2**31-1, widget=UnfoldAdminIntegerFieldWidget)

    def __init__(self, version, data=None):
        self.version = version
        case = version.approval
        project = case.application
        initial = {**initial_parameters(version), "duration": project.duration,
                   "specialties": list(project.specialties.values_list("pk", flat=True)), **case.agreed}
        super().__init__(data, initial=initial)
        self.fields["head"].label_from_instance = head_label
        self.initial["head"] = case.head_id
        quotas = case.agreed.get("quotas", version.details.get("quotas", {}))
        for key, label in quota_labels():
            self.fields[key] = forms.IntegerField(
                label=label, min_value=0, max_value=2**31-1, initial=quotas.get(key),
                required=False, widget=UnfoldAdminIntegerFieldWidget,
            )

        for field in self.fields.values():
            field.widget.attrs["form"] = "match-plan"

    def quota_groups(self):
        for faculty in faculties_with_specialties():
            expanded = False
            for specialty in faculty["specialties"]:
                for row in (specialty, *specialty["profiles"]):
                    field = self[row["quota_id"]]
                    row["field"] = field
                    if field.errors or field.value() not in (None, "", 0, "0"):
                        expanded = True
            faculty["expanded"] = expanded
            yield faculty

    def clean(self):
        values = super().clean()
        if self.errors:
            return values
        quotas = {key: values[key] for key, _ in quota_labels() if values[key]}
        if sum(quotas.values()) != values["seats"]:
            raise ValidationError("Сумма квот должна равняться числу мест.")
        result = allocation_state(self.version.source.allocation_key, quotas)
        if result["errors"]:
            raise ValidationError(list(result["errors"].values()))
        mapping = specialty_map()
        if any(not mapping.get(pk) for pk in result["profile_seats"]):
            raise ValidationError("В справочнике отсутствует направление для выбранного профиля.")
        self.plan = {key: values[key] for key in ("type", "theme", "duration", "seats")}
        self.plan.update(head=values["head"].pk, quotas=quotas, profile_seats=result["profile_seats"],
                         specialties=[item.pk for item in values["specialties"]])
        return values

    def save(self, actor):
        case = self.version.approval
        decide(case.pk, actor, Stage.CPD, self.version.number, Action.APPROVE,
               expected_decision_id=last_decision_id(case), parameters=self.plan)


def confirm_plan(case, version, plan):
    if not matching_complete(version):
        raise ValidationError("Подтвердите сопоставления людей и организаций.")
    head = direction_heads().select_for_update().filter(pk=plan["head"]).first()
    if not head:
        raise ValidationError("Выберите действующего руководителя направления.")
    previous = case.agreed or {**initial_parameters(version), "quotas": version.details.get("quotas")}
    old = case.head
    case.direction = None
    case.head = head
    case.agreed = plan
    apply_plan(case.application, plan)
    changes = {key: {"before": previous.get(key), "after": value} for key, value in plan.items()
               if key != "head" and previous.get(key) != value}
    if old != head:
        changes["Руководитель направления"] = {"before": head_label(old) if old else "—", "after": head_label(head)}
    return changes
