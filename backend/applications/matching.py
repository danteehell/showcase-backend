from django import forms
from unfold.widgets import UnfoldAdminSelect2Widget

from users.models import User
from .models import ContactMatch


class PersonField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.get_full_name()} · {obj.email} · №{obj.pk}"


class ContactForm(forms.Form):
    def __init__(self, version, data=None):
        super().__init__(data)
        self.version = version
        latest = version.contacts.last()
        for key, label in (("applicant", "Заявитель"), ("leader", "Кандидат в руководители")):
            contact = version.details.get(key, {})
            if key == "leader" and contact.get("mode") != "candidate":
                continue
            self.fields[key] = PersonField(
                label=label, help_text=" · ".join(contact.get(k, "") for k in ("name", "email", "phone")),
                required=False, empty_label="Без учётной записи", widget=UnfoldAdminSelect2Widget,
                queryset=User.objects.order_by("last_name", "email"),
                initial=getattr(latest, key + "_id", None),
            )

    def save(self, actor):
        ContactMatch.objects.create(version=self.version, actor=actor, **self.cleaned_data)
