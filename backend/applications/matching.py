from functools import partial
from urllib.parse import urlsplit

from django import forms
from django.db import IntegrityError, transaction
from unfold.widgets import UnfoldAdminSelect2Widget

from users.models import Partner, PartnerRepresentative, User
from .models import ContactMatch, OrganizationMatch


def contact_targets(version):
    yield ContactMatch.Target.APPLICANT
    if version.details.get("leader", {}).get("mode") == "candidate":
        yield ContactMatch.Target.LEADER


def current_contact(contacts, target):
    return next((getattr(item, target + "_id") for item in contacts
                 if item.target in (target, ContactMatch.Target.BOTH)), None)


def identity(version, target):
    person = version.details.get(target, {})
    return tuple(person.get(key) for key in ("name", "email", "phone"))


def confirmed_matches(version):
    """Carry confirmations across consecutive snapshots without copying audit entries."""
    people, organizations = {}, {}
    previous = None
    history = version.approval.versions.filter(number__lte=version.number).order_by("number")
    for item in history.prefetch_related("contacts", "organizations"):
        rows = item.details.get("partners", [])
        if previous:
            old_rows = previous.details.get("partners", [])
            if old_rows != rows:
                # Reordering is safe only for unambiguous rows.
                organizations = {
                    index: organizations[old_rows.index(row)]
                    for index, row in enumerate(rows)
                    if rows.count(row) == old_rows.count(row) == 1 and old_rows.index(row) in organizations
                }
        contacts = sorted(item.contacts.all(), key=lambda match: match.pk, reverse=True)
        current = {}
        for target in contact_targets(item):
            selected = current_contact(contacts, target)
            if not selected and previous and identity(previous, target) == identity(item, target):
                selected = people.get(target)
            if target == ContactMatch.Target.APPLICANT and not selected:
                selected = version.approval.application.applicant_id
            if selected:
                current[target] = selected
        people = current
        for match in sorted(item.organizations.all(), key=lambda match: match.pk):
            organizations[match.position] = match.partner_id
        previous = item
    return people, organizations


def missing_matches(version):
    people, positions = confirmed_matches(version)
    for target in contact_targets(version):
        if target not in people:
            message = "Привяжите заявителя." if target == ContactMatch.Target.APPLICANT else "Привяжите кандидата в руководители."
            yield forms.ValidationError(message, code="missing_match", params={"target": target.value})
    partners = version.details.get("partners", [])
    if not partners:
        yield "В заявке нет партнёра или заказчика."
    for index, partner in enumerate(partners):
        if index not in positions:
            yield forms.ValidationError(
                "Привяжите организацию «%(company)s».", code="missing_match",
                params={"company": partner["company"], "target": f"org_{index}"},
            )


def person_label(user):
    name = " ".join(part.strip() for part in (user.last_name, user.first_name, user.middle_name) if part.strip())
    return " · ".join(filter(None, (name, user.get_role_display(), user.email)))


def matching_panels(version):
    users = User.objects.order_by("last_name", "first_name", "middle_name", "email")
    choices = [("", "Выберите учётную запись"), ("new", "Создать и привязать контакт без доступа к системе")]
    choices.extend((str(user.pk), person_label(user)) for user in users)
    people, previous = confirmed_matches(version)
    for target in contact_targets(version):
        initial = people.get(target)
        yield target.value, partial(ContactForm, target=target, choices=choices, initial=initial)

    rows = version.details.get("partners", [])
    if rows:
        partners = list(Partner.objects.order_by("name", "pk"))
        aliases = set(OrganizationMatch.objects.values_list("alias", "partner_id"))
        for index in range(len(rows)):
            yield f"org_{index}", partial(
                OrganizationForm, index=index, partners=partners, aliases=aliases, initial=previous.get(index),
            )


class MatchingSelect(UnfoldAdminSelect2Widget):
    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        if value == "":
            option["attrs"]["disabled"] = True
        return option


class ContactForm(forms.Form):
    def __init__(self, version, data=None, *, target, choices, initial):
        super().__init__(data)
        self.version = version
        self.target = target
        self.confirmed_label = dict(choices).get(str(initial), "")
        self.confirmed = bool(initial)
        self.fields[target] = forms.ChoiceField(
            label="Учётная запись",
            choices=choices, widget=MatchingSelect, initial=initial,
        )

    def save(self, actor):
        selected = self.cleaned_data[self.target]
        created = None
        if selected == "new":
            contact = self.version.details.get(self.target, {})
            email = contact.get("email", "").strip().lower()
            name = contact.get("name", "").split(maxsplit=2)
            if not email or not name:
                raise forms.ValidationError("Для создания контакта нужны ФИО и почта.")
            if User.objects.filter(email__iexact=email).exists():
                raise forms.ValidationError("Такая почта уже есть. Выберите запись из списка.")
            last, first, middle = (name + ["", ""])[:3]
            user = User(email=email, last_name=last, first_name=first, middle_name=middle,
                        phone=contact.get("phone") or "", max_contact=contact.get("max_contact") or "",
                        telegram=contact.get("telegram") or "", role=User.Roles.CONTACT, is_active=False)
            user.set_unusable_password()
            try:
                user.full_clean(validate_unique=False)
            except forms.ValidationError as error:
                raise forms.ValidationError(error.messages) from error
            try:
                with transaction.atomic():
                    user.save()
            except IntegrityError as error:
                raise forms.ValidationError("Обновите карточку и выберите существующую запись.") from error
            selected = user.pk
            created = {"id": selected, "name": person_label(user)}
        ContactMatch.objects.create(
            version=self.version, actor=actor, target=self.target,
            **{self.target + "_id": int(selected)},
        )
        return created


def link_representative(partner_id, row):
    name = (row.get("contact") or "").split(maxsplit=2)
    if not name:
        return
    partner = Partner.objects.select_for_update().get(pk=partner_id)
    last, first, middle = (name + ["", ""])[:3]
    if partner.representatives.filter(
        user__last_name__iexact=last, user__first_name__iexact=first,
        user__middle_name__iexact=middle, user__role=User.Roles.PARTNER,
    ).exists():
        return
    user = User(
        phone=row.get("phone") or "",
        last_name=last, first_name=first, middle_name=middle,
        role=User.Roles.PARTNER, is_active=False,
    )
    user.set_unusable_password()
    user.full_clean()
    user.save()
    PartnerRepresentative.objects.create(user=user, partner=partner)


class OrganizationForm(forms.Form):
    def __init__(self, version, data=None, *, index, partners, aliases, initial):
        super().__init__(data)
        self.version = version
        self.index = index
        self.confirmed = bool(initial)
        self.row = row = version.details["partners"][index]
        name = row["company"]
        domain = urlsplit(row["website"]).hostname
        placeholder = "Выберите организацию"
        choices = [("", placeholder), ("new", "Создать и привязать организацию")]
        for partner in partners:
            match = (
                name.casefold() == partner.name.casefold() or (name, partner.pk) in aliases
                or domain and domain == urlsplit(partner.website or "").hostname
            )
            title = partner.name
            if partner.pk == initial:
                self.confirmed_label = title
                match = False
            choices.append((str(partner.pk), f"Возможное совпадение · {title}" if match else title))
        self.fields[f"org_{index}"] = forms.ChoiceField(
            label="Организация", choices=choices, initial=initial,
            widget=MatchingSelect,
        )

    @transaction.atomic
    def save(self, actor):
        selected = self.cleaned_data[f"org_{self.index}"]
        created = None
        if selected == "new":
            if Partner.objects.filter(name__iexact=self.row["company"]).exists():
                raise forms.ValidationError("Организация с таким названием уже есть. Выберите её из списка.")
            partner = Partner.objects.create(
                name=self.row["company"], website=self.row["website"] if len(self.row["website"]) <= 200 else None,
            )
            selected = partner.pk
            created = {"id": selected, "name": partner.name}
        link_representative(selected, self.row)
        OrganizationMatch.objects.create(
            version=self.version, actor=actor, position=self.index, alias=self.row["company"], partner_id=selected,
        )
        return created
