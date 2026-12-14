from django import forms
from django.core.exceptions import ValidationError
from unfold.widgets import (
    UnfoldAdminIntegerFieldWidget, UnfoldAdminSelectWidget, UnfoldAdminSelect2MultipleWidget,
)

from showcase.models import ProjectApplication
from showcase.catalog import apply_plan
from users.models import Specialty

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


class PlanForm(forms.Form):
    type = forms.ChoiceField(label="Тип", choices=type_choices, widget=UnfoldAdminSelectWidget)
    theme = forms.ChoiceField(label="Тематика", choices=theme_choices, widget=UnfoldAdminSelectWidget)
    duration = forms.ChoiceField(label="Срок", choices=ProjectApplication.Duration.choices, widget=UnfoldAdminSelectWidget)
    specialties = forms.ModelMultipleChoiceField(
        label="Направления участия", queryset=Specialty.objects.all(), widget=UnfoldAdminSelect2MultipleWidget,
    )
    direction = forms.ChoiceField(label="Направление согласования и руководитель", widget=UnfoldAdminSelectWidget)
    seats = forms.IntegerField(label="Всего мест", min_value=1, max_value=2**31-1, widget=UnfoldAdminIntegerFieldWidget)

    def __init__(self, version, data=None):
        self.version = version
        case = version.approval
        project = case.application
        initial = {**initial_parameters(version), "duration": project.duration,
                   "specialties": list(project.specialties.values_list("pk", flat=True)), **case.agreed}
        super().__init__(data, initial=initial)
        self.fields["direction"].choices = [("", "Выберите направление")] + [
            (f"{item.pk}/{item.head_id}", f"{item} · {item.head or 'руководитель отсутствует'}")
            for item in Specialty.objects.select_related("head")
        ]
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
        self.plan = {key: values[key] for key in ("type", "theme", "duration", "seats", "direction")}
        self.plan.update(quotas=quotas, profile_seats=result["profile_seats"],
                         specialties=[item.pk for item in values["specialties"]])
        return values

    def save(self, actor):
        case = self.version.approval
        decide(case.pk, actor, Stage.CPD, self.version.number, Action.APPROVE,
               expected_decision_id=last_decision_id(case), parameters=self.plan)


def confirm_plan(case, version, plan):
    if not matching_complete(version):
        raise ValidationError("Подтвердите сопоставления людей и организаций.")
    direction_id, head_id = plan["direction"].split("/")
    direction = Specialty.objects.select_for_update().get(pk=direction_id)
    head = direction.head
    if not head or not head.is_active or not head.is_staff or not head.is_direction_head() or str(head.pk) != head_id:
        raise ValidationError("Выберите направление с действующим руководителем.")
    previous = case.agreed or {**initial_parameters(version), "quotas": version.details.get("quotas")}
    case.direction = direction
    case.head = head
    case.agreed = plan
    apply_plan(case.application, plan)
    return {key: {"before": previous.get(key), "after": value} for key, value in plan.items()
            if previous.get(key) != value}
