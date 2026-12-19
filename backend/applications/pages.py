from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import Approval, ApprovalDecision
from .author_access import has_access
from .forms import ApplicationFieldsForm
from .intake import PartnerForm, allow_year, quota_catalog, SECTIONS
from .profile_catalog import faculties_with_specialties


PLACEHOLDERS = {
    "title": "Введите название проекта",
    "relevance": "Опишите, почему данная тема важна и актуальна сегодня",
    "problem": "Опишите существующую проблему, которую вы хотите решить",
    "goal": "Сформулируйте цель вашего проекта",
    "tasks": "Перечислите основные задачи, которые необходимо выполнить",
    "result": "Опишите, какой результат вы планируете получить",
}

CONTACT_PLACEHOLDERS = {
    "name": "Введите фамилию, имя и отчество",
    "workplace": "Укажите организацию",
    "phone": "+7 (___) ___-__-__",
    "email": "name@example.com",
    "telegram": "Укажите @имя пользователя",
    "max_contact": "Укажите ссылку на профиль в MAX",
}

INTAKE_PLACEHOLDERS = {
    "applicant": {**CONTACT_PLACEHOLDERS, "source": "Например, из рассылки университета"},
    "project": {"budget": "Введите целую сумму в рублях"},
    "partner": {
        "company": "Введите название организации",
        "website": "https://example.com",
        "contact": "Введите имя контактного лица",
        "phone": CONTACT_PLACEHOLDERS["phone"],
    },
    "leader": CONTACT_PLACEHOLDERS,
    "support": {"details": "Опишите, какую поддержку окажет партнёр или заказчик"},
    "team": {"seats": "Введите число участников"},
    "comments": {"text": "Добавьте сведения, для которых не нашлось поля в заявке"},
}

FIELD_HELP = {
    "relevance": "Степень важности проекта в данный момент и в данной ситуации для решения определённой проблемы, задачи или вопроса",
    "problem": "Конкретная проблема, которую решает проект",
    "goal": "Итог, который предполагается получить в ходе выполнения проекта",
    "tasks": "Действия, которые необходимо выполнить для достижения цели",
    "result": "Образ планируемого результата проекта. Для проектов продолжительностью более года укажите также результат для ближайшего учебного года",
}

FACULTY_ICONS = {
    "ФИТ": "faculty-it",
    "ФМ": "faculty-engineering",
    "ФЭиУ": "faculty-economics",
    "ТФ": "faculty-transport",
    "ПИ": "faculty-print",
    "ИИДиЖ": "faculty-publishing",
    "ИГиИК": "faculty-graphics",
    "ФУиГХ": "faculty-urbanism",
    "ФХТиБ": "faculty-chemistry",
}


def picker_faculties():
    catalog = faculties_with_specialties()
    order = list(FACULTY_ICONS)
    catalog.sort(key=lambda group: order.index(group["code"]) if group["code"] in order else len(order))
    for faculty in catalog:
        faculty["icon"] = FACULTY_ICONS.get(faculty["code"])
    return catalog


def application_form():
    form = ApplicationFieldsForm()
    for name, field in form.fields.items():
        field.help_text = FIELD_HELP.get(name, "")
        described_by = [f"{name}-count", f"{name}-error"]
        if field.help_text:
            described_by.append(f"{name}-help")
        field.widget.attrs.update({
            "placeholder": PLACEHOLDERS[name],
            "aria-describedby": " ".join(described_by),
        })
    return form


def intake_form(section, form_class, *, prefix=None):
    form = form_class(prefix=prefix or section)
    for name, placeholder in INTAKE_PLACEHOLDERS[section].items():
        form.fields[name].widget.attrs["placeholder"] = placeholder
    return form


@never_cache
@require_GET
def application_page(request, approval_id=None):
    from .ownership import drafts
    from uuid import uuid4

    if request.user.is_authenticated and approval_id is None:
        choices = list(drafts(request.user))
        if len(choices) > 1 and request.session.get("selected_draft") not in {d.pk for d in choices}:
            return render(request, "applications/choose.html", {"drafts": choices})
    request.session.setdefault("form_storage", uuid4().hex)
    approval = None
    decision = None
    if approval_id is not None:
        approval = Approval.objects.filter(pk=approval_id).first()
        if not approval or not has_access(request, approval):
            return redirect("author_request_link")
        if approval.stage != Approval.Stage.RETURNED:
            return redirect("author_status", approval_id=approval_id)
        decision = ApprovalDecision.objects.filter(
            version__approval=approval, version__number=approval.number, action=ApprovalDecision.Action.RETURN,
        ).last()

    sections = {f"{name}_form": intake_form(name, form) for name, form in SECTIONS.items()}
    owner = approval.application.applicant if approval else request.user
    if owner and owner.is_authenticated:
        field = sections["applicant_form"].fields["name"]
        field.initial = owner.get_full_name()
        field.widget.attrs["readonly"] = True
    if approval and approval.has_academic_year():
        allow_year(sections["project_form"])
    return render(request, "applications/page.html", {
        "form": application_form(),
        **sections,
        "partner_form": intake_form("partner", PartnerForm, prefix="partner-__index__"),
        "legacy_quota_rows": [row for row in quota_catalog() if row["id"] != "any"],
        "faculties": picker_faculties(),
        "owned": Approval.objects.filter(application__applicant=request.user) if request.user.is_authenticated and not approval else [],
        "revision": approval,
        "return_decision": decision,
    })
