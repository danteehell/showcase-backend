from functools import partial
from urllib.parse import urlsplit

from django import forms
from django.db import IntegrityError, transaction
from unfold.widgets import UnfoldAdminSelect2Widget

from users.models import Partner, User
from .models import ContactMatch, OrganizationMatch


def contact_targets(version):
    yield ContactMatch.Target.APPLICANT
    if version.details.get("leader", {}).get("mode") == "candidate":
        yield ContactMatch.Target.LEADER


def current_contact(contacts, target):
    return next((getattr(item, target + "_id") for item in contacts
                 if item.target in (target, ContactMatch.Target.BOTH)), None)


def match_history(version, model):
    if not version.author_version_id:
        return model.objects.filter(version=version)
    return model.objects.filter(
        version__approval_id=version.approval_id,
        version__number__range=(version.author_version.number, version.number),
    )


def missing_matches(version):
    contacts = list(match_history(version, ContactMatch).order_by("-pk"))
    for target in contact_targets(version):
        if not current_contact(contacts, target):
            message = "Привяжите заявителя." if target == ContactMatch.Target.APPLICANT else "Привяжите кандидата в руководители."
            yield forms.ValidationError(message, code="missing_match", params={"target": target.value})
    positions = set(match_history(version, OrganizationMatch).values_list("position", flat=True))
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
    contacts = list(match_history(version, ContactMatch).order_by("-pk"))
    for target in contact_targets(version):
        initial = current_contact(contacts, target)
        yield target.value, partial(ContactForm, target=target, choices=choices, initial=initial)

    rows = version.details.get("partners", [])
    if rows:
        partners = list(Partner.objects.order_by("name", "pk"))
        aliases = set(OrganizationMatch.objects.values_list("alias", "partner_id"))
        previous = {m.position: m.partner_id for m in match_history(version, OrganizationMatch).order_by("pk")}
        for index in range(len(rows)):
            yield f"org_{index}", partial(
                OrganizationForm, index=index, partners=partners, aliases=aliases, initial=previous.get(index),
            )


class ContactForm(forms.Form):
    def __init__(self, version, data=None, *, target, choices, initial):
        super().__init__(data)
        self.version = version
        self.target = target
        self.confirmed_label = dict(choices).get(str(initial), "")
        self.confirmed = bool(initial)
        self.fields[target] = forms.ChoiceField(
            label="Учётная запись",
            choices=choices, widget=UnfoldAdminSelect2Widget, initial=initial,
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
                        role=User.Roles.CONTACT, is_active=False)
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


class OrganizationSelect(UnfoldAdminSelect2Widget):
    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        if value == "":
            option["attrs"]["disabled"] = True
        return option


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
            widget=OrganizationSelect(attrs={"data-placeholder": placeholder}),
        )

    def save(self, actor):
        selected = self.cleaned_data[f"org_{self.index}"]
        created = None
        if selected == "new":
            if Partner.objects.filter(name__iexact=self.row["company"]).exists():
                raise forms.ValidationError("Организация с таким названием уже есть. Выберите её из списка.")
            partner = Partner.objects.create(
                contact_person=self.row.get("contact"), phone=self.row.get("phone"),
                name=self.row["company"], website=self.row["website"] if len(self.row["website"]) <= 200 else None,
            )
            selected = partner.pk
            created = {"id": selected, "name": partner.name}
        OrganizationMatch.objects.create(
            version=self.version, actor=actor, position=self.index, alias=self.row["company"], partner_id=selected,
        )
        return created
