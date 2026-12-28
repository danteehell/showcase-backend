import logging

from django import forms
from django.contrib import admin, messages

from applications.snapshot import support_field
from django.db.models import Count, Prefetch, Q
from django.urls import NoReverseMatch, reverse
from django.utils.html import format_html

from unfold.admin import ModelAdmin, TabularInline
from unfold.contrib.filters.admin import (
    AutocompleteSelectFilter,
    AutocompleteSelectMultipleFilter,
)

from users.admin_permissions import (
    AdminOnlyMixin,
    is_admin_user,
    is_curator_user,
)

from .models import (
    Project,
    ProjectPartner,
    ProjectType,
    ProjectTheme,
    ProjectLocation,
    ProjectApplication,
    ProjectEnrollment,
    ProjectListItem,
)


logger = logging.getLogger(__name__)

admin.site.site_header = "Управление проектами"
admin.site.site_title = "Управление проектами"
admin.site.index_title = "Панель управления"


COURSE_CHOICES = [(str(i), f"{i} курс") for i in range(1, 7)]


def get_student_profile(student):
    return getattr(student, "student_profile", None)


def get_student_group(student):
    profile = get_student_profile(student)

    if profile is None:
        return "Профиль не заполнен"

    if profile.group is None:
        return "Группа не указана"

    return profile.group.name


def get_student_course(student):
    profile = get_student_profile(student)

    if profile is None:
        return "—"

    return f"{profile.course} курс"


def student_admin_link(student):
    url = reverse(
        "admin:users_user_change",
        args=[student.pk],
    )

    return format_html(
        '<a href="{}">{}</a>',
        url,
        student.get_full_name() or student.email,
    )


class ProjectListItemInline(TabularInline):
    after_section = "project-showcase"
    model = ProjectListItem
    extra = 0
    fields = ("type", "text")
    ordering = ("type", "id")
    verbose_name = "Элемент проекта"
    verbose_name_plural = "Задачи и технологии"

    def _has_project_access(self, request, obj):
        return bool(
            obj
            and (
                is_admin_user(request)
                or (
                    is_curator_user(request)
                    and obj.curator_id == request.user.pk
                )
            )
        )

    def has_view_permission(self, request, obj=None):
        return self._has_project_access(request, obj)

    def has_add_permission(self, request, obj=None):
        return self._has_project_access(request, obj)

    def has_change_permission(self, request, obj=None):
        return self._has_project_access(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self._has_project_access(request, obj)


class ProjectEnrollmentInline(TabularInline):
    after_section = "project-end"
    model = ProjectEnrollment
    extra = 0
    can_delete = False
    show_change_link = False

    fields = (
        "student_name",
        "student_email",
        "student_group",
        "student_course",
        "created_at",
    )

    readonly_fields = fields
    ordering = ("-created_at",)
    verbose_name = "Записавшийся студент"
    verbose_name_plural = "Записанные студенты"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "student",
            "student__student_profile__group",
        )

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return bool(
            obj
            and (
                is_admin_user(request)
                or (
                    is_curator_user(request)
                    and obj.curator_id == request.user.pk
                )
            )
        )

    @admin.display(description="Студент")
    def student_name(self, obj):
        return (
            obj.student.get_full_name()
            or obj.student.email
        )

    @admin.display(description="Email")
    def student_email(self, obj):
        return obj.student.email

    @admin.display(description="Группа")
    def student_group(self, obj):
        return get_student_group(obj.student)

    @admin.display(description="Курс")
    def student_course(self, obj):
        return get_student_course(obj.student)


class LookupAdmin(AdminOnlyMixin, ModelAdmin):
    actions = None

    list_display = (
        "name",
        "slug",
        "is_active",
        "is_visible_in_filter",
        "sort_order",
    )

    list_editable = (
        "is_active",
        "is_visible_in_filter",
        "sort_order",
    )

    list_filter = (
        "is_active",
        "is_visible_in_filter",
    )

    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    ordering = ("sort_order", "name")
    list_per_page = 50


@admin.register(ProjectType)
class ProjectTypeAdmin(LookupAdmin):
    pass


@admin.register(ProjectTheme)
class ProjectThemeAdmin(LookupAdmin):
    pass


@admin.register(ProjectLocation)
class ProjectLocationAdmin(LookupAdmin):
    pass


@admin.register(ProjectApplication)
class ProjectApplicationAdmin(AdminOnlyMixin, ModelAdmin):
    actions = None

    list_display = (
        "id",
        "title",
        "applicant_name",
        "applicant_email",
        "applicant_group",
        "specialties_display",
        "status_badge",
        "created_at",
    )

    list_display_links = ("title",)

    list_filter = (
        "status",
        "created_at",
        "rejection_reason_choice",
        "type",
        "theme",
        "duration",
    )

    search_fields = (
        "title",
        "relevance",
        "problem",
        "applicant__email",
        "applicant__first_name",
        "applicant__last_name",
        "applicant__middle_name",
        "applicant__student_profile__group__name",
    )

    date_hierarchy = "created_at"
    ordering = ("-created_at", "-pk")
    list_per_page = 25
    save_on_top = True

    readonly_fields = (
        "applicant",
        "status",
        "rejection_reason_choice",
        "rejection_reason_text",
        "title",
        "short_description",
        "relevance",
        "problem",
        "goal",
        "tasks",
        "expected_result",
        "type",
        "theme",
        "specialties",
        "duration",
        "first_name",
        "workplace",
        "contact_email",
        "phone",
        "mag_profile",
        "telegram_profile",
        "preliminary_budget",
        "created_at",
        "updated_at",
    )

    fieldsets = (
        (
            "Заявитель и статус",
            {
                "classes": ("collapse",),
                "fields": (
                    "applicant",
                    "status",
                    "first_name",
                    "workplace",
                    "contact_email",
                    "phone",
                    "mag_profile",
                    "telegram_profile",
                ),
            },
        ),
        (
            "Описание проекта",
            {
                "classes": ("collapse",),
                "fields": (
                    "title",
                    "short_description",
                    "relevance",
                    "problem",
                    "goal",
                    "tasks",
                    "expected_result",
                ),
            },
        ),
        (
            "Тип и параметры проекта",
            {
                "classes": ("collapse",),
                "fields": (
                    "type",
                    "theme",
                    "specialties",
                    "duration",
                    "preliminary_budget",
                ),
            },
        ),
        (
            "Решение по заявке",
            {
                "classes": ("collapse",),
                "fields": (
                    "rejection_reason_choice",
                    "rejection_reason_text",
                ),
            },
        ),
        (
            "Системная информация",
            {
                "classes": ("collapse",),
                "fields": (
                    "created_at",
                    "updated_at",
                ),
            },
        ),
    )

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .filter(intake_status__isnull=True)
            .select_related(
                "applicant",
                "applicant__student_profile__group",
                "type",
                "theme",
            )
            .prefetch_related("specialties")
        )

    @admin.display(
        description="Заявитель",
        ordering="applicant__last_name",
    )
    def applicant_name(self, obj):
        return student_admin_link(obj.applicant)

    @admin.display(description="Группа")
    def applicant_group(self, obj):
        return get_student_group(obj.applicant)

    @admin.display(
        description="Email",
        ordering="applicant__email",
    )
    def applicant_email(self, obj):
        return obj.applicant.email

    @admin.display(description="Направления")
    def specialties_display(self, obj):
        return ", ".join(
            specialty.code or specialty.name
            for specialty in obj.specialties.all()
        ) or "Не указаны"

    @admin.display(
        description="Статус",
        ordering="status",
    )
    def status_badge(self, obj):
        colors = {
            ProjectApplication.Status.PENDING: (
                "#D97706",
                "#FFFBEB",
            ),
            ProjectApplication.Status.APPROVED: (
                "#059669",
                "#ECFDF5",
            ),
            ProjectApplication.Status.REJECTED: (
                "#DC2626",
                "#FEF2F2",
            ),
        }

        color, background = colors.get(
            obj.status,
            ("#6B7280", "#F3F4F6"),
        )

        return format_html(
            '<span style="display:inline-block;padding:3px 9px;'
            'border-radius:999px;color:{};background:{};'
            'font-weight:600;white-space:nowrap">{}</span>',
            color,
            background,
            obj.get_status_display(),
        )

    def has_delete_permission(self, request, obj=None):
        if obj and obj.status == ProjectApplication.Status.APPROVED:
            return False

        return super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        if queryset.filter(
            status=ProjectApplication.Status.APPROVED
        ).exists():
            self.message_user(
                request,
                (
                    "Нельзя удалять одобренные заявки: "
                    "созданный проект не связан с заявкой в базе данных."
                ),
                level=messages.ERROR,
            )
            return

        super().delete_queryset(request, queryset)


class ProjectPartnerInline(AdminOnlyMixin, TabularInline):
    show_title = False
    after_section = "project-info"

    def has_add_permission(self, request, obj=None):
        return is_admin_user(request)

    verbose_name_plural = "Партнёры и заказчики проекта"
    model = ProjectPartner
    extra = 0
    autocomplete_fields = ("partner",)


class ProjectAdminForm(forms.ModelForm):
    support_kinds = support_field()
    courses = forms.MultipleChoiceField(
        choices=COURSE_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Курсы студентов",
    )

    def clean_courses(self):
        return [int(v) for v in self.cleaned_data["courses"]]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.initial["courses"] = [str(c) for c in (self.instance.courses or [])]


@admin.register(Project)
class ProjectAdmin(ModelAdmin):
    form = ProjectAdminForm
    readonly_preprocess_fields = {
        field: lambda value: value or admin.site.empty_value_display
        for field in ("specialties", "courses")
    }

    @admin.display(description="Организации")
    def organizations_display(self, obj):
        return ", ".join(str(link.partner) for link in obj.organizations.all()) or self.get_empty_value_display()

    def save_model(self, request, obj, form, change):
        if not change:
            obj.is_published = True
        super().save_model(request, obj, form, change)

    actions = None

    list_display = (
        "id",
        "title",
        "type",
        "organizations_display",
        "curator",
        "display_specialties",
        "enrollment_count",
        "spots_remaining",
        "internship_display",
        "is_active",
        "updated_at",
    )

    list_display_links = ("title",)
    list_editable = ("is_active",)

    list_filter = (
        "is_active",
        "internship",
        ("type", AutocompleteSelectFilter),
        ("theme", AutocompleteSelectFilter),
        "location",
        "organizations__partner",
        ("curator", AutocompleteSelectFilter),
        ("specialties", AutocompleteSelectMultipleFilter),
    )

    search_fields = (
        "title",
        "short_description",
        "relevance",
        "problem",
        "goal",
        "tasks",
        "expected_result",
        "type__name",
        "theme__name",
        "organizations__partner__name",
        "curator__email",
        "curator__first_name",
        "curator__last_name",
    )

    autocomplete_fields = (
        "type",
        "theme",
        "specialties",
        "location",
        "curator",
    )

    date_hierarchy = "created_at"
    ordering = ("-created_at", "-pk")
    list_per_page = 25

    list_select_related = (
        "type",
        "theme",
        "location",
        "curator",
    )

    inlines = (
        ProjectPartnerInline,
        ProjectListItemInline,
        ProjectEnrollmentInline,
    )

    applicant_fields = (
        "applicant_name",
        "applicant_workplace",
        "applicant_phone",
        "applicant_email",
        "applicant_telegram",
        "applicant_max_contact",
        "applicant_mag",
        "applicant_source",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
        "enrollment_summary",
        *applicant_fields,
        "support_display",
        "internship_display",
        "availability_display",
    )

    save_on_top = True

    change_form_template = "admin/projects/project/change_form.html"

    @staticmethod
    def applicant_value(obj, key, fallback=None):
        application = getattr(obj, "application", None)
        details = application.details.get("applicant", {}) if application else {}
        return details.get(key) or getattr(application, fallback or key, "")

    @admin.display(description="Фамилия, имя, отчество")
    def applicant_name(self, obj):
        if not obj.applicant_id:
            return self.applicant_value(obj, "name", "first_name")
        return format_html(
            '<a class="text-primary-600" href="{}">{}</a>',
            reverse("admin:users_user_change", args=[obj.applicant_id]),
            obj.applicant.get_full_name(),
        )

    @admin.display(description="Место работы")
    def applicant_workplace(self, obj):
        return self.applicant_value(obj, "workplace")

    @admin.display(description="Телефон")
    def applicant_phone(self, obj):
        return obj.applicant.phone if obj.applicant_id else self.applicant_value(obj, "phone")

    @admin.display(description="Электронная почта")
    def applicant_email(self, obj):
        return self.applicant_value(obj, "email", "contact_email") or getattr(obj.applicant, "email", "")

    @admin.display(description="Telegram")
    def applicant_telegram(self, obj):
        return obj.applicant.telegram if obj.applicant_id else self.applicant_value(obj, "telegram", "telegram_profile")

    @admin.display(description="MAX")
    def applicant_max_contact(self, obj):
        return obj.applicant.max_contact if obj.applicant_id else self.applicant_value(obj, "max_contact")

    @admin.display(description="Профиль в МАГ")
    def applicant_mag(self, obj):
        return self.applicant_value(obj, "mag_profile")

    @admin.display(description="Источник информации о проектной деятельности")
    def applicant_source(self, obj):
        return self.applicant_value(obj, "source")

    @admin.display(description="Виды поддержки")
    def support_display(self, obj):
        return support_field().widget.render(
            "support_kinds", obj.support_kinds, attrs={"disabled": True, "id": "id_support_kinds"}
        )

    def change_view(self, request, object_id, form_url="", extra_context=None):
        request.project_preview = request.method == "GET" and request.GET.get("edit") != "1"
        params = request.GET.copy()
        params.pop("edit", None)
        view_url = request.path + ("?" + params.urlencode() if params else "")
        params["edit"] = "1"
        context = {
            **(extra_context or {}),
            "project_preview": request.project_preview,
            "edit_url": request.path + "?" + params.urlencode(),
            "view_url": view_url,
        }
        return super().change_view(request, object_id, form_url, context)

    def has_module_permission(self, request):
        return (
            is_admin_user(request)
            or is_curator_user(request)
        )

    def has_view_permission(self, request, obj=None):
        if is_admin_user(request):
            return True

        if is_curator_user(request):
            return (
                obj is None
                or obj.curator_id == request.user.pk
            )

        return False

    def has_change_permission(self, request, obj=None):
        if obj is not None and getattr(request, "project_preview", False):
            return False
        return self.has_view_permission(request, obj)

    def has_add_permission(self, request):
        return is_admin_user(request)

    def has_delete_permission(self, request, obj=None):
        return is_admin_user(request)

    def get_queryset(self, request):
        enrollment_queryset = (
            ProjectEnrollment.objects.select_related(
                "student",
                "student__student_profile__group",
            )
        )

        queryset = (
            super()
            .get_queryset(request)
            .select_related(
                "type",
                "theme",
                "location",
                "applicant",
                "application",
                "curator",
            )
            .prefetch_related(
                "specialties",
                "organizations__partner",
                "list_items",
                Prefetch(
                    "enrollments",
                    queryset=enrollment_queryset,
                ),
            )
            .annotate(
                enrollment_total=Count(
                    "enrollments",
                    distinct=True,
                )
            )
        )

        if is_admin_user(request):
            queryset = queryset.filter(Q(is_published=True) | Q(application__approval__stage="approved"))
        elif is_curator_user(request):
            queryset = queryset.filter(is_published=True, curator=request.user)
        else:
            return queryset.none()

        return queryset

    def get_fieldsets(self, request, obj=None):
        sections = []
        manager = is_admin_user(request)
        if manager and obj:
            contacts = tuple(field for field in self.applicant_fields if getattr(self, field)(obj))
            if contacts:
                sections.append(("Информация о заявителе", {"fields": contacts}))

        description = [
            "title", ("type", "theme"), "duration", "relevance", "problem",
            "goal", "tasks", "expected_result",
        ]
        if manager:
            description.append("preliminary_budget")
        sections.append(("Информация о проекте", {"fields": description, "classes": ("project-info",)}))
        if manager:
            support = "support_display" if getattr(request, "project_preview", False) else "support_kinds"
            sections.extend([
                ("Руководитель проекта", {"fields": ("curator",)}),
                ("Нефинансовая поддержка проекта", {"fields": (support, "support_details")}),
            ])

        flags = ("internship_display", "availability_display") if getattr(request, "project_preview", False) else ("is_active",)
        sections.extend([
            ("Проектная команда", {
                "fields": ("specialties", "spots_remaining", "enrollment_summary"),
            }),
            ("Параметры витрины", {
                "fields": ("short_description", "courses", "location",
                           "location_address", *flags),
                "classes": ("project-showcase",),
            }),
            ("Системная информация", {"fields": ("created_at", "updated_at"), "classes": ("project-end",)}),
        ])
        return sections

    def get_autocomplete_fields(self, request):
        if is_curator_user(request):
            return ()

        return super().get_autocomplete_fields(request)

    @admin.display(description="Доступен")
    def availability_display(self, obj):
        return "Да" if obj.is_active else "Нет"

    @admin.display(description="Стажировка", ordering="internship")
    def internship_display(self, obj):
        return "Есть" if obj.internship else "Нет"

    def get_list_display(self, request):
        if is_curator_user(request):
            return (
                "title",
                "enrollment_count",
                "spots_remaining",
                "internship_display",
                "is_active",
                "updated_at",
            )

        return super().get_list_display(request)

    def get_list_filter(self, request):
        if is_curator_user(request):
            return (
                "is_active",
                "internship",
                "type",
                "theme",
                "location",
            )

        return super().get_list_filter(request)

    @admin.display(description="Направления")
    def display_specialties(self, obj):
        return ", ".join(
            specialty.code or specialty.name
            for specialty in obj.specialties.all()
        ) or self.get_empty_value_display()

    @admin.display(
        description="Записано студентов",
        ordering="enrollment_total",
    )
    def enrollment_count(self, obj):
        return obj.enrollment_total

    @admin.display(description="Участники")
    def enrollment_summary(self, obj):
        count = obj.enrollment_total

        if count == 0:
            return "Пока никто не записался"

        return f"Записано студентов: {count}"


class CuratorProjectFilter(admin.SimpleListFilter):
    title = "Проект"
    parameter_name = "project"

    def lookups(self, request, model_admin):
        return Project.objects.published().filter(
            curator=request.user,
        ).order_by("title").values_list(
            "pk",
            "title",
        )

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(
                project_id=self.value()
            )

        return queryset


@admin.register(ProjectEnrollment)
class ProjectEnrollmentAdmin(ModelAdmin):
    actions = None

    list_display = (
        "student_name",
        "student_email",
        "student_group",
        "student_course",
        "project",
        "created_at",
    )

    list_filter = (
        "project",
        "created_at",
    )

    search_fields = (
        "student__email",
        "student__first_name",
        "student__last_name",
        "student__middle_name",
        "student__student_profile__group__name",
        "project__title",
    )

    list_select_related = (
        "student",
        "project",
    )

    date_hierarchy = "created_at"
    ordering = ("-created_at", "-pk")
    list_per_page = 50

    fields = (
        "project",
        "student_name",
        "student_email",
        "student_group",
        "student_course",
        "created_at",
    )

    readonly_fields = fields

    def has_module_permission(self, request):
        return (
            is_admin_user(request)
            or is_curator_user(request)
        )

    def has_view_permission(self, request, obj=None):
        if is_admin_user(request):
            return True

        if is_curator_user(request):
            return (
                obj is None
                or obj.project.curator_id == request.user.pk
            )

        return False

    def has_change_permission(self, request, obj=None):
        if is_admin_user(request):
            return True

        if is_curator_user(request):
            return (
                obj is None
                or obj.project.curator_id == request.user.pk
            )

        return False

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_list_filter(self, request):
        if is_curator_user(request):
            return (
                CuratorProjectFilter,
                "created_at",
            )

        return super().get_list_filter(request)

    def get_queryset(self, request):
        queryset = (
            super()
            .get_queryset(request)
            .select_related(
                "project",
                "student",
                "student__student_profile__group",
            )
        )

        if is_curator_user(request):
            queryset = queryset.filter(
                project__curator=request.user
            )

        return queryset

    @admin.display(
        description="Студент",
        ordering="student__last_name",
    )
    def student_name(self, obj):
        return (
            obj.student.get_full_name()
            or obj.student.email
        )

    @admin.display(
        description="Email",
        ordering="student__email",
    )
    def student_email(self, obj):
        return obj.student.email

    @admin.display(
        description="Группа",
        ordering="student__student_profile__group__name",
    )
    def student_group(self, obj):
        return get_student_group(obj.student)

    @admin.display(
        description="Курс",
        ordering="student__student_profile__course",
    )
    def student_course(self, obj):
        return get_student_course(obj.student)


def _dashboard_item(
    request,
    model_label,
    title,
    description,
    icon,
):
    model = next(
        (
            registered_model
            for registered_model in admin.site._registry
            if registered_model._meta.label_lower == model_label
        ),
        None,
    )

    if model is None:
        return None

    model_admin = admin.site._registry[model]

    if not model_admin.has_module_permission(request):
        return None

    permissions = model_admin.get_model_perms(request)

    if not (
        permissions.get("view")
        or permissions.get("change")
    ):
        return None

    try:
        url = reverse(
            (
                f"admin:{model._meta.app_label}_"
                f"{model._meta.model_name}_changelist"
            )
        )

    except NoReverseMatch:
        return None

    return {
        "url": url,
        "title": title,
        "description": description,
        "icon": icon,
    }


def _dashboard_section(
    request,
    title,
    icon,
    items,
):
    visible_items = [
        item
        for item in items
        if item is not None
    ]

    if not visible_items:
        return None

    return {
        "title": title,
        "icon": icon,
        "items": visible_items,
    }


def dashboard_callback(request, context):
    inbox = _dashboard_item(
        request,
        "applications.approval",
        "Входящие заявки",
        "Рассмотрение и согласование заявок на проекты",
        "inbox",
    )
    if is_curator_user(request):
        sections = [
            _dashboard_section(
                request,
                "Моя работа",
                "workspaces",
                [
                    _dashboard_item(
                        request,
                        "showcase.project",
                        "Мои проекты",
                        "Проекты, закреплённые за вами",
                        "folder_open",
                    ),
                    _dashboard_item(
                        request,
                        "showcase.projectenrollment",
                        "Мои студенты",
                        (
                            "Студенты, записавшиеся "
                            "на ваши проекты"
                        ),
                        "groups",
                    ),
                ],
            )
        ]

        title = "Моя рабочая панель"

    elif is_admin_user(request):
        sections = [
            _dashboard_section(
                request,
                "Проектная деятельность",
                "dashboard",
                [
                    inbox,
                    _dashboard_item(
                        request,
                        "showcase.project",
                        "Проекты",
                        (
                            "Создание, редактирование "
                            "и сопровождение проектов"
                        ),
                        "folder_open",
                    ),
                    _dashboard_item(
                        request,
                        "showcase.projectenrollment",
                        "Записи студентов",
                        "Списки участников проектов",
                        "groups",
                    ),
                ],
            ),
            _dashboard_section(
                request,
                "Биржа задач",
                "task_alt",
                [
                    _dashboard_item(
                        request,
                        "tasks.task",
                        "Задачи",
                        "Управление задачами биржи",
                        "task_alt",
                    ),
                    _dashboard_item(
                        request,
                        "tasks.taskcategory",
                        "Категории задач",
                        "Группировка и классификация задач",
                        "category",
                    ),
                    _dashboard_item(
                        request,
                        "tasks.taskskill",
                        "Навыки",
                        "Навыки и уровни подготовки",
                        "psychology",
                    ),
                    _dashboard_item(
                        request,
                        "tasks.taskassignment",
                        "Назначения задач",
                        "Работа с назначениями студентов",
                        "assignment_ind",
                    ),
                ],
            ),
            _dashboard_section(
                request,
                "Пользователи",
                "groups",
                [
                    _dashboard_item(
                        request,
                        "users.user",
                        "Все пользователи",
                        "Учётные записи и роли",
                        "people",
                    ),
                    _dashboard_item(
                        request,
                        "users.studentproxy",
                        "Студенты",
                        "Студенческие учётные записи",
                        "school",
                    ),
                    _dashboard_item(
                        request,
                        "users.employeeproxy",
                        "Сотрудники",
                        "Учётные записи сотрудников",
                        "badge",
                    ),
                    _dashboard_item(
                        request,
                        "users.curatorproxy",
                        "Кураторы",
                        "Профили и кураторы проектов",
                        "person",
                    ),
                    _dashboard_item(
                        request,
                        "users.adminproxy",
                        "Начальники ЦПД",
                        "Администраторы центра",
                        "admin_panel_settings",
                    ),
                    _dashboard_item(
                        request,
                        "users.directionheadproxy",
                        "Руководители направлений",
                        (
                            "Ответственные за направления "
                            "подготовки"
                        ),
                        "supervisor_account",
                    ),
                    _dashboard_item(
                        request,
                        "users.deanproxy",
                        "Деканы",
                        "Пользователи с ролью декана",
                        "account_balance",
                    ),
                    _dashboard_item(
                        request,
                        "users.partnerproxy",
                        "Представители партнёров",
                        (
                            "Учётные записи представителей "
                            "организаций"
                        ),
                        "business_center",
                    ),
                ],
            ),
            _dashboard_section(
                request,
                "Партнёры",
                "handshake",
                [
                    _dashboard_item(
                        request,
                        "users.partner",
                        "Компании-партнёры",
                        (
                            "Организации, участвующие "
                            "в проектах"
                        ),
                        "business",
                    ),
                    _dashboard_item(
                        request,
                        "users.partnerrepresentative",
                        "Связи с партнёрами",
                        (
                            "Представители и связанные "
                            "организации"
                        ),
                        "handshake",
                    ),
                ],
            ),
            _dashboard_section(
                request,
                "Учебная структура",
                "school",
                [
                    _dashboard_item(
                        request,
                        "users.faculty",
                        "Факультеты",
                        "Факультеты университета",
                        "account_balance",
                    ),
                    _dashboard_item(
                        request,
                        "users.specialty",
                        "Направления подготовки",
                        (
                            "Направления и ответственные"
                        ),
                        "school",
                    ),
                    _dashboard_item(
                        request,
                        "users.department",
                        "Кафедры",
                        "Кафедры университета",
                        "domain",
                    ),
                    _dashboard_item(
                        request,
                        "users.group",
                        "Учебные группы",
                        (
                            "Группы и направления "
                            "подготовки"
                        ),
                        "groups",
                    ),
                ],
            ),
            _dashboard_section(
                request,
                "Настройки витрины",
                "tune",
                [
                    _dashboard_item(
                        request,
                        "showcase.projecttype",
                        "Типы проектов",
                        "Справочник типов проектов",
                        "category",
                    ),
                    _dashboard_item(
                        request,
                        "showcase.projecttheme",
                        "Тематики проектов",
                        "Справочник тематик проектов",
                        "label",
                    ),
                    _dashboard_item(
                        request,
                        "showcase.projectlocation",
                        "Локации",
                        "Справочник локаций проектов",
                        "location_on",
                    ),
                ],
            ),
            _dashboard_section(
                request,
                "История действий",
                "history",
                [
                    _dashboard_item(
                        request,
                        "audit.auditentry",
                        "Журнал действий",
                        (
                            "Просмотр и управление "
                            "историей изменений"
                        ),
                        "history",
                    ),
                ],
            ),
        ]

        title = "Панель управления"

    else:
        sections = [
            _dashboard_section(request, "Проектная деятельность", "dashboard", [inbox])
        ]
        title = "Панель управления"

    context["dashboard_sections"] = [
        section
        for section in sections
        if section
    ]

    context["title"] = title
    context["subtitle"] = None

    return context