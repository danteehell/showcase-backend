from functools import partial
from urllib.parse import urlsplit

from django import forms
from unfold.widgets import UnfoldAdminSelect2Widget

from showcase.models import ProjectPartner
from users.models import Partner, User
from .models import ContactMatch, OrganizationMatch


def contact_targets(version):
    yield ContactMatch.Target.APPLICANT
    if version.details.get("leader", {}).get("mode") == "candidate":
        yield ContactMatch.Target.LEADER


def matching_complete(version):
    targets = set(version.contacts.values_list("target", flat=True))
    if ContactMatch.Target.BOTH not in targets and not targets.issuperset(contact_targets(version)):
        return False
    positions = set(version.organizations.values_list("position", flat=True))
    partners = version.details.get("partners", [])
    return bool(partners) and positions.issuperset(range(len(partners)))


def person_label(user):
    name = " ".join(part.strip() for part in (user.last_name, user.first_name, user.middle_name) if part.strip())
    return " · ".join(filter(None, (name, user.get_role_display(), user.email)))


def matching_panels(version):
    users = User.objects.order_by("last_name", "first_name", "middle_name", "email")
    choices = [("", "Выберите учётную запись"), ("none", "Без учётной записи")]
    choices.extend((str(user.pk), person_label(user)) for user in users)
    contacts = sorted(version.contacts.all(), key=lambda item: item.pk)
    for target in contact_targets(version):
        latest = next((item for item in reversed(contacts)
                       if item.target in (target, ContactMatch.Target.BOTH)), None)
        initial = (getattr(latest, target + "_id") or "none") if latest else ""
        yield target.value, partial(ContactForm, target=target, choices=choices, initial=initial)

    rows = version.details.get("partners", [])
    if rows:
        partners = list(Partner.objects.order_by("name", "pk"))
        aliases = set(OrganizationMatch.objects.values_list("alias", "partner_id"))
        previous = {m.position: m.partner_id for m in version.organizations.order_by("pk")}
        for index in range(len(rows)):
            yield f"org_{index}", partial(
                OrganizationForm, index=index, partners=partners, aliases=aliases, initial=previous.get(index),
            )


class ContactForm(forms.Form):
    def __init__(self, version, data=None, *, target, choices, initial):
        super().__init__(data)
        self.version = version
        self.target = target
        self.confirmed = bool(initial)
        contact = version.details.get(target, {})
        self.fields[target] = forms.ChoiceField(
            label=target.label, help_text=" · ".join(filter(None, (
                contact.get("name"), contact.get("email"), contact.get("phone"),
            ))),
            choices=choices, widget=UnfoldAdminSelect2Widget, initial=initial,
        )

    def save(self, actor):
        selected = self.cleaned_data[self.target]
        ContactMatch.objects.create(
            version=self.version, actor=actor, target=self.target,
            **{self.target + "_id": None if selected == "none" else int(selected)},
        )


class OrganizationForm(forms.Form):
    def __init__(self, version, data=None, *, index, partners, aliases, initial):
        super().__init__(data)
        self.version = version
        self.index = index
        self.confirmed = bool(initial)
        self.row = row = version.details["partners"][index]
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
            choices=choices, widget=UnfoldAdminSelect2Widget, initial=initial,
        )

    def save(self, actor):
        selected = self.cleaned_data[f"org_{self.index}"]
        created = None
        if selected == "new":
            partner = Partner.objects.create(
                name=self.row["company"], website=self.row["website"] if len(self.row["website"]) <= 200 else None,
            )
            selected = partner.pk
            created = {"id": selected, "name": partner.name}
        OrganizationMatch.objects.create(
            version=self.version, actor=actor, position=self.index, alias=self.row["company"], partner_id=selected,
        )
        return created
