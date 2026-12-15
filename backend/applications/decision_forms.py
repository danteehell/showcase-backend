from django import forms
from unfold.widgets import UnfoldAdminTextareaWidget, UnfoldBooleanWidget

from .approval import Action, Stage, decide, last_decision_id


def decision_labels(stage):
    approve = {
        Stage.CPD: "Согласовать и направить руководителю",
        Stage.DEPARTMENT: "Согласовать и направить в ректорат",
        Stage.RECTORATE: "Одобрить заявку",
    }
    recipient = {
        Stage.CPD: "автору",
        Stage.DEPARTMENT: "в ЦПД",
        Stage.RECTORATE: "руководителю направления",
    }
    return {
        Action.APPROVE: approve[stage],
        Action.RETURN: f"Вернуть {recipient[stage]}",
        Action.REJECT: "Окончательно отклонить",
    }


class DecisionForm(forms.Form):
    action = forms.ChoiceField(widget=forms.HiddenInput)

    def __init__(self, version, data=None, *, selected):
        super().__init__(data)
        self.version = version
        self.fields["action"].choices = [(selected.value, selected.label)]
        self.fields["action"].initial = selected.value
        if selected in (Action.RETURN, Action.REJECT):
            self.fields["reason"] = forms.CharField(
                label="Комментарий к возврату" if selected == Action.RETURN else "Причина отказа",
                widget=UnfoldAdminTextareaWidget(attrs={"rows": 4}),
                error_messages={"required": "Укажите причину возврата или отказа."},
            )
        if selected == Action.REJECT:
            self.fields["confirm"] = forms.BooleanField(
                label="Подтверждаю окончательный отказ", widget=UnfoldBooleanWidget,
                error_messages={"required": "Подтвердите отказ."},
            )

    def save(self, actor):
        case = self.version.approval
        decide(case.pk, actor, case.stage, self.version.number, self.cleaned_data["action"],
               expected_decision_id=last_decision_id(case), reason=self.cleaned_data.get("reason", ""))
