from django import forms
from unfold.widgets import UnfoldAdminSelectWidget, UnfoldAdminTextareaWidget, UnfoldBooleanWidget

from .approval import Action, Stage, decide, last_decision_id


class DecisionForm(forms.Form):
    action = forms.ChoiceField(label="Решение", widget=UnfoldAdminSelectWidget)
    reason = forms.CharField(label="Комментарий к возврату или причина отказа", required=False,
                             widget=UnfoldAdminTextareaWidget)
    confirm = forms.BooleanField(label="Подтверждаю окончательный отказ", required=False,
                                 widget=UnfoldBooleanWidget)

    def __init__(self, version, data=None):
        super().__init__(data)
        self.version = version
        actions = [Action.RETURN, Action.REJECT]
        if version.approval.stage != Stage.CPD:
            actions.insert(0, Action.APPROVE)
        self.fields["action"].choices = [("", "Выберите решение")] + [(a.value, a.label) for a in actions]

    def clean(self):
        values = super().clean()
        if values.get("action") == Action.REJECT and not values.get("confirm"):
            self.add_error("confirm", "Подтвердите отказ.")
        return values

    def save(self, actor):
        case = self.version.approval
        decide(case.pk, actor, case.stage, self.version.number, self.cleaned_data["action"],
               expected_decision_id=last_decision_id(case), reason=self.cleaned_data["reason"])
