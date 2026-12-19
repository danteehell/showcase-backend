from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

from users.models import LegacyQuota
from .profile_catalog import allocation_ids


class PlaceholderSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if option["value"] == "":
            option["attrs"]["disabled"] = True
        return option


class IntakeChoiceField(forms.ChoiceField):
    widget = PlaceholderSelect


def choices(*entries):
    return (("", "Выберите"), *entries)


PHONE = RegexValidator(r"^\+?[0-9][0-9 ()-]*[0-9]$", "Укажите номер телефона.")


def phone_field(label):
    return forms.CharField(label=label, max_length=40, validators=[PHONE], widget=forms.TextInput(attrs={"type": "tel"}))


class ApplicantForm(forms.Form):
    regulation = forms.BooleanField(label="Подтверждаю ознакомление с регламентом")
    name = forms.CharField(label="Фамилия, имя, отчество", max_length=200)
    workplace = forms.CharField(label="Место работы", max_length=200)
    phone = phone_field("Телефон")
    email = forms.EmailField(label="Адрес e-mail")
    max_contact = forms.CharField(label="MAX", max_length=120, required=False)
    telegram = forms.CharField(label="Telegram", max_length=120, required=False)
    source = forms.CharField(label="Откуда вы узнали о проектной деятельности в Московском Политехе?", max_length=300, required=False)
    consent = forms.BooleanField(label="Даю согласие на обработку персональных данных")


def type_choices():
    from showcase.catalog import options
    return choices(*options("type").items())


def theme_choices():
    from showcase.catalog import options
    return choices(*options("theme").items())


class ProjectForm(forms.Form):
    type = IntakeChoiceField(label="Тип проекта", choices=type_choices)
    theme = IntakeChoiceField(label="Тематика проекта", choices=theme_choices)
    duration = IntakeChoiceField(label="Срок реализации проекта", choices=(("semester", "Один семестр"),("academic_year", "Учебный год"),))
    budget = forms.IntegerField(
        label="Предварительный бюджет проекта, руб.", min_value=0, max_value=10**12,
        error_messages={"invalid": "Укажите бюджет целым числом рублей."},
    )


def whole_rubles(value):
    """Display or prefill amounts saved under the former decimal budget field."""
    if value in (None, ""):
        return ""
    try:
        amount = Decimal(str(value))
        if amount.is_finite() and 0 <= amount <= 10**12:
            return int(amount.to_integral_value(rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        pass
    return value


class PartnerForm(forms.Form):
    company = forms.CharField(label="Название предприятия", max_length=200)
    kind = IntakeChoiceField(label="Тип сотрудничества", choices=choices(("partner", "Партнёр"), ("customer", "Заказчик")))
    website = forms.URLField(label="Сайт предприятия", max_length=500, assume_scheme="https")
    contact = forms.CharField(label="Контактное лицо", max_length=200)
    phone = phone_field("Телефон контактного лица")


class LeaderForm(forms.Form):
    mode = IntakeChoiceField(label="Кто будет вести проект", choices=choices(
        ("self", "Готов вести самостоятельно"), ("candidate", "Предлагаю кандидатуру"),
    ))
    name = ApplicantForm.base_fields["name"]
    workplace = ApplicantForm.base_fields["workplace"]
    phone = ApplicantForm.base_fields["phone"]
    email = ApplicantForm.base_fields["email"]
    telegram = ApplicantForm.base_fields["telegram"]
    max_contact = ApplicantForm.base_fields["max_contact"]


class SupportOptions(forms.CheckboxSelectMultiple):
    template_name = "applications/support_options.html"


class SupportForm(forms.Form):
    kinds = forms.MultipleChoiceField(
        label="Варианты поддержки", required=False, widget=SupportOptions, choices=(
            ("Образовательные и экспертные ресурсы", (
                ("classes", "Участие специалистов в проведении мастер-классов и/или лекций"),
                ("consultations", "Участие специалистов в проведении консультаций"),
            )),
            ("Инфраструктура и оборудование", (
                ("equipment", "Доступ к оборудованию и технике"),
                ("samples", "Образцы продукции, техники, узлов и деталей"),
                ("materials", "Комплектующие и материалы"),
                ("software", "Лицензии на ПО"),
            )),
            ("Рабочие площадки и стажировки", (
                ("site", "Реализация проекта на площадке партнёра"),
                ("internships", "Стажировка или практика для участников проекта"),
            )),
        ),
    )
    details = forms.CharField(label="Уточните варианты нефинансовой поддержки", required=False, max_length=3000,
                              widget=forms.Textarea(attrs={
                                  "rows": 3,
                                  "aria-describedby": "id_support-details_helptext id_support-details_count",
                              }), help_text="Укажите наименования, объёмы, сроки и условия.")


class TeamForm(forms.Form):
    seats = forms.IntegerField(label="Планируемое количество участников проекта", initial=25, min_value=1, max_value=2**31 - 1)


class CommentsForm(forms.Form):
    text = forms.CharField(label="Дополнительные комментарии", required=False,
                           widget=forms.Textarea(attrs={"rows": 3}))


SECTIONS = {
    "applicant": ApplicantForm, "project": ProjectForm, "leader": LeaderForm,
    "support": SupportForm, "team": TeamForm, "comments": CommentsForm,
}


def quota_catalog():
    yield {"id": "any", "level": "0", "label": "Любые специальности"}
    for row in LegacyQuota.objects.order_by("pk"):
        extra = {"specialty": row.specialty_label} if row.level == 3 else {"level": str(row.level)}
        yield {"id": str(row.pk), "label": row.name, **extra}


def quota_ids():
    return allocation_ids() | {"any"} | {str(pk) for pk in LegacyQuota.objects.values_list("pk", flat=True)}


def draft_details(value):
    if not isinstance(value, dict):
        raise ValidationError({"__all__": ["Ожидались дополнительные сведения заявки."]})
    partners = value.get("partners", [])
    quotas = value.get("quotas", {})
    if (
        not isinstance(partners, list) or len(partners) > 100
        or not isinstance(quotas, dict) or quotas.keys() - quota_ids()
        or any(not isinstance(count, str) or len(count) > 16 for count in quotas.values())
    ):
        raise ValidationError({"__all__": ["Некорректные сведения о партнёрах или квотах."]})

    def clean_section(raw, form):
        if not isinstance(raw, dict):
            raise ValidationError({"__all__": ["Некорректный раздел заявки."]})
        cleaned = {}
        for key, field in form.base_fields.items():
            if key not in raw:
                continue
            entry = raw[key]
            if isinstance(field, forms.BooleanField):
                valid = type(entry) is bool
            elif isinstance(field, forms.MultipleChoiceField):
                valid = isinstance(entry, list) and len(entry) <= 8 and all(
                    isinstance(item, str) and field.valid_value(item) for item in entry
                )
            else:
                limit = getattr(field, "max_length", None) or (100_000 if form is CommentsForm else 32)
                valid = isinstance(entry, str) and len(entry) <= limit and not any(
                    char == "\x00" or 0xD800 <= ord(char) <= 0xDFFF for char in entry
                )
            if not valid:
                raise ValidationError({"__all__": [f"Некорректное значение поля «{field.label}»."]})
            cleaned[key] = entry
        return cleaned

    return {
        **{key: clean_section(value.get(key, {}), form) for key, form in SECTIONS.items()},
        "partners": [clean_section(partner, PartnerForm) for partner in partners],
        "quotas": quotas,
    }


def allow_year(form):
    form.fields["duration"].choices = choices(("semester", "1 семестр"), ("academic_year", "Учебный год"))


def submission_details(value, *, allow_academic_year=False):
    data = draft_details(value)
    errors = {}

    def check(prefix, form_class, values):
        form = form_class(values)
        if prefix == "project" and allow_academic_year:
            allow_year(form)
        if prefix == "leader" and values.get("mode") == "self":
            for name in tuple(form.fields):
                if name != "mode":
                    del form.fields[name]
        if not form.is_valid():
            errors.update({f"{prefix}-{name}": messages for name, messages in form.errors.items()})
        return form.cleaned_data

    cleaned = {key: check(key, form, data[key]) for key, form in SECTIONS.items()}
    cleaned["partners"] = [check(f"partner-{i}", PartnerForm, partner) for i, partner in enumerate(data["partners"])]
    if not cleaned["partners"]:
        errors["partners"] = ["Добавьте хотя бы одного партнёра или заказчика."]

    quotas = {}
    for key, count in data["quotas"].items():
        if not count.isascii() or not count.isdecimal() or int(count) > 2**31 - 1:
            errors["quotas"] = ["Для квот укажите целое неотрицательное число мест."]
            break
        if int(count):
            quotas[key] = int(count)
    if "quotas" not in errors and sum(quotas.values()) != cleaned["team"].get("seats"):
        errors["quotas"] = ["Сумма квот должна равняться планируемому числу участников."]
    if errors:
        raise ValidationError(errors)

    cleaned["quotas"] = quotas
    return cleaned
