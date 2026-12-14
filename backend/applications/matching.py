from urllib.parse import urlsplit

from django import forms
from unfold.widgets import UnfoldAdminSelect2Widget

from projects.models import ProjectPartner
from projects.service import set_organizations
from users.models import Partner, User
from .models import ContactMatch, OrganizationMatch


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


class OrganizationForm(forms.Form):
    def __init__(self, version, data=None):
        super().__init__(data)
        self.version = version
        self.rows = version.details.get("partners", [])
        partners = list(Partner.objects.all())
        aliases = set(OrganizationMatch.objects.values_list("alias", "partner_id"))
        previous = {m.position: m.partner_id for m in version.organizations.order_by("pk")}
        for index, row in enumerate(self.rows):
            name = row["company"]
            domain = urlsplit(row["website"]).hostname
            choices = [("", "Выберите организацию"), ("new", "Создать новую организацию")]
            for partner in partners:
                match = (
                    name.casefold() == partner.name.casefold() or (name, partner.pk) in aliases
                    or domain and domain == urlsplit(partner.website or "").hostname
                )
                title = f"{partner.name} · №{partner.pk}"
                choices.append((str(partner.pk), f"Возможное совпадение · {title}" if match else title))
            self.fields[f"org_{index}"] = forms.ChoiceField(
                label=f"{ProjectPartner.Role(row['kind']).label} · {name}",
                help_text=" · ".join(row[key] for key in ("website", "contact", "phone")),
                choices=choices, widget=UnfoldAdminSelect2Widget, initial=previous.get(index),
            )

    def save(self, actor):
        links = set()
        for index, row in enumerate(self.rows):
            selected = self.cleaned_data[f"org_{index}"]
            if selected == "new":
                partner = Partner.objects.create(
                    name=row["company"], website=row["website"] if len(row["website"]) <= 200 else None,
                )
                partner_id = partner.pk
            else:
                partner_id = int(selected)
            OrganizationMatch.objects.create(
                version=self.version, actor=actor, position=index, alias=row["company"], partner_id=partner_id,
            )
            links.add((partner_id, row["kind"]))
        set_organizations(self.version.approval.application.project, links)
