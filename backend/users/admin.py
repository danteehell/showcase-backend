from django import forms
from django.urls import reverse
from django.utils.html import format_html_join
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from unfold.admin import ModelAdmin, StackedInline
from unfold.forms import AdminPasswordChangeForm
from unfold.widgets import UnfoldAdminPasswordWidget, UnfoldAdminTextInputWidget

from .admin_permissions import AdminOnlyMixin

from .models import (
    AdminProxy,
    CuratorProfile,
    CuratorProxy,
    DeanProxy,
    Department,
    DirectionHeadProxy,
    Faculty,
    Group,
    Partner,
    PartnerProxy,
    PartnerRepresentative,
    RectorProxy,
    Specialty,
    StudentProfile,
    StudentProxy,
    EmployeeProxy,
    EducationalProgram,
    User,
)


class NoActionsAdminMixin(AdminOnlyMixin):
    actions = None


class StudentProfileInline(StackedInline):
    model = StudentProfile
    can_delete = False
    verbose_name_plural = "Учебная информация"
    extra = 1
    max_num = 1
    fk_name = "user"
    fields = ("group", "course", "specialty")


class CuratorProfileInline(StackedInline):
    model = CuratorProfile
    can_delete = False
    verbose_name_plural = "Рабочая информация"
    extra = 1
    max_num = 1
    fk_name = "user"
    fields = ("department",)


class PartnerRepresentativeInline(StackedInline):
    model = PartnerRepresentative
    verbose_name_plural = "Представляемые партнёры"
    extra = 1
    fk_name = "user"
    autocomplete_fields = ("partner",)
    fields = ("partner",)


class CustomUserCreationForm(UserCreationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("password1", "password2"):
            field = self.fields[name]
            field.widget = UnfoldAdminPasswordWidget(attrs=field.widget.attrs)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email", "last_name", "first_name", "middle_name", "role")


class CustomUserChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = "__all__"


@admin.register(Specialty)
class SpecialtyAdmin(NoActionsAdminMixin, ModelAdmin):
    list_display = ("code", "name", "faculty_names", "head")
    list_filter = ("educationalprogram__faculty", "head")
    search_fields = (
        "code",
        "name",
        "educationalprogram__faculty__name",
        "head__email",
        "head__last_name",
    )
    list_select_related = ("head",)
    ordering = ("code",)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("educationalprogram_set__faculty")

    @admin.display(description="Факультеты")
    def faculty_names(self, obj):
        return obj.faculty_names or self.get_empty_value_display()

    def get_readonly_fields(self, request, obj=None):
        # Existing quota keys include this value.
        if obj and obj.educationalprogram_set.exists():
            return ("code",)
        return super().get_readonly_fields(request, obj)


@admin.register(Faculty)
class FacultyAdmin(NoActionsAdminMixin, ModelAdmin):
    fields = ("name", "abbreviation", "dean")
    list_display = ("name", "abbreviation", "dean")
    search_fields = (
        "name",
        "abbreviation",
        "dean__email",
        "dean__first_name",
        "dean__last_name",
    )
    list_select_related = ("dean",)
    ordering = ("name",)


@admin.register(EducationalProgram)
class EducationalProgramAdmin(NoActionsAdminMixin, ModelAdmin):
    list_display = ("name", "faculty", "specialty")
    fields = ("faculty", "specialty", "name", "description")
    search_fields = ("name", "faculty__abbreviation", "specialty__code", "specialty__name")
    list_filter = ("faculty",)
    list_select_related = ("faculty", "specialty")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Department)
class DepartmentAdmin(NoActionsAdminMixin, ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)
    ordering = ("name",)


@admin.register(Group)
class GroupAdmin(NoActionsAdminMixin, ModelAdmin):
    list_display = ("name", "specialty", "year")
    list_filter = ("year", "specialty__educationalprogram__faculty")
    search_fields = (
        "name",
        "specialty__code",
        "specialty__name",
    )
    list_select_related = ("specialty",)
    ordering = ("name",)


class CompanyWebsiteWidget(UnfoldAdminTextInputWidget):
    input_type = "url"


class PartnerForm(forms.ModelForm):
    class Meta:
        model = Partner
        fields = "__all__"
        widgets = {"website": CompanyWebsiteWidget}


@admin.register(Partner)
class PartnerModelAdmin(NoActionsAdminMixin, ModelAdmin):
    delete_confirmation_template = "admin/users/partner/confirm_delete.html"

    def render_delete_form(self, request, context):
        if context["protected"] and not context["perms_lacking"]:
            from applications.models import OrganizationMatch
            from showcase.models import ProjectPartner

            partner = context["object"]
            context["matches"] = OrganizationMatch.objects.filter(partner=partner).select_related(
                "version__approval__application", "actor",
            ).order_by("version__approval_id", "-version__number", "-pk")
            context["projects"] = ProjectPartner.objects.filter(partner=partner).select_related("project")
        return super().render_delete_form(request, context)

    form = PartnerForm
    exclude = ("internship",)
    readonly_fields = ("contact_links",)
    fieldsets = (
        ("Информация об организации", {"fields": ("name", "short_name", "website", "email")}),
        ("Контактное лицо", {"fields": ("contact_links", "is_curator_contact")}),
    )

    @admin.display(description="Контактное лицо")
    def contact_links(self, obj):
        if not obj or not obj.pk:
            return "—"
        return format_html_join(
            ", ", '<a class="text-primary-600" href="{}">{}</a>',
            ((reverse("admin:users_partnerproxy_change", args=[rep.user_id]), rep.user.get_full_name())
             for rep in obj.representatives.select_related("user").filter(user__role=User.Roles.PARTNER)),
        ) or "—"

    list_display = (
        "name",
        "short_name",
        "email",
        "contact_links",
        "is_curator_contact",
    )
    list_display_links = ("name",)
    list_editable = ("is_curator_contact",)
    list_filter = ("is_curator_contact",)
    search_fields = (
        "name",
        "short_name",
        "email",
        "representatives__user__last_name",
        "representatives__user__first_name",
        "representatives__user__phone",
    )
    ordering = ("name",)


@admin.register(PartnerRepresentative)
class PartnerRepresentativeAdmin(NoActionsAdminMixin, ModelAdmin):
    list_display = ("user", "partner")
    list_filter = ("partner",)
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
        "partner__name",
    )
    list_select_related = ("user", "partner")


@admin.register(User)
class CustomUserAdmin(AdminOnlyMixin, BaseUserAdmin, ModelAdmin):
    form = CustomUserChangeForm
    add_form = CustomUserCreationForm
    change_password_form = AdminPasswordChangeForm

    list_display = (
        "email",
        "display_full_name",
        "role",
        "enrolled_project",
        "is_active",
    )
    list_display_links = ("email", "display_full_name")
    list_editable = ("is_active",)
    list_filter = ("role", "is_staff", "is_superuser", "is_active")
    search_fields = (
        "email",
        "first_name",
        "last_name",
        "middle_name",
    )
    ordering = ("-date_joined",)

    fieldsets = (
        (None, {"fields": ("email",)}),
        (
            "Персональная информация",
            {"fields": ("last_name", "first_name", "middle_name", "phone", "max_contact", "telegram", "additional_contact")},
        ),
        (
            "Роль и статус",
            {"fields": ("role", "is_active")},
        ),
        (
            "Права Django",
            {
                "fields": (
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (
            "Даты",
            {"fields": ("last_login", "date_joined")},
        ),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "role", "password1", "password2"),
            },
        ),
    )

    readonly_fields = ("last_login", "date_joined")

    def get_fieldsets(self, request, obj=None):
        sections = super().get_fieldsets(request, obj)
        if self.model is User and obj and obj.is_partner() and not obj.email:
            return sections[1:]
        return sections

    def save_model(self, request, obj, form, change):
        obj.is_staff = bool(
            obj.is_superuser
            or obj.role in (
                User.Roles.ADMIN,
                User.Roles.CURATOR,
                User.Roles.DIRECTION_HEAD,
                User.Roles.RECTOR,
            )
        )

        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related(
            "project_enrollments__project",
        )

    def get_inlines(self, request, obj):
        if obj is None:
            return []

        if obj.role == User.Roles.STUDENT:
            return [StudentProfileInline]

        if obj.role == User.Roles.CURATOR:
            return [CuratorProfileInline]

        if obj.role == User.Roles.PARTNER:
            return [PartnerRepresentativeInline]

        return []

    @admin.display(description="ФИО")
    def display_full_name(self, obj):
        return obj.get_full_name()

    @admin.display(description="Проект")
    def enrolled_project(self, obj):
        if obj.role != User.Roles.STUDENT:
            return self.get_empty_value_display()

        enrollment = next(iter(obj.project_enrollments.all()), None)

        if enrollment:
            return enrollment.project.title

        return "Не записан"


class RoleProxyAdmin(CustomUserAdmin):
    role_value = None
    role_inlines = ()

    fieldsets = (
        (None, {"fields": ("email",)}),
        (
            "Персональная информация",
            {"fields": ("last_name", "first_name", "middle_name", "phone", "max_contact", "telegram")},
        ),
        ("Статус", {"fields": ("is_active",)}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "last_name", "first_name", "middle_name", "password1", "password2"),
            },
        ),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            role=self.role_value,
        )

    def get_inlines(self, request, obj):
        return self.role_inlines

    def save_model(self, request, obj, form, change):
        obj.role = self.role_value
        super().save_model(request, obj, form, change)


@admin.register(StudentProxy)
class StudentAdmin(RoleProxyAdmin):
    role_value = User.Roles.STUDENT
    role_inlines = (StudentProfileInline,)

    list_display = (
        "email",
        "display_full_name",
        "enrolled_project",
        "display_course",
        "display_specialty",
        "is_active",
    )
    list_display_links = ("email",)
    list_editable = ("is_active",)
    list_filter = (
        "student_profile__course",
        "student_profile__specialty",
        "is_active",
    )
    readonly_fields = ("enrolled_project",)

    fieldsets = (
        (None, {"fields": ("email",)}),
        (
            "Персональная информация",
            {"fields": ("last_name", "first_name", "middle_name", "phone", "max_contact", "telegram")},
        ),
        ("Проект", {"fields": ("enrolled_project",)}),
        ("Статус", {"fields": ("is_active",)}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "student_profile__group",
            "student_profile__specialty",
        )

    @admin.display(description="Курс")
    def display_course(self, obj):
        profile = getattr(obj, "student_profile", None)

        if profile:
            return f"{profile.course} курс"

        return self.get_empty_value_display()

    @admin.display(description="Специальность")
    def display_specialty(self, obj):
        profile = getattr(obj, "student_profile", None)

        if profile and profile.specialty:
            return profile.specialty.name

        return self.get_empty_value_display()


@admin.register(EmployeeProxy)
class EmployeeAdmin(RoleProxyAdmin):
    role_value = User.Roles.EMPLOYEE
    list_display = ("email", "display_full_name", "is_active")
    list_display_links = ("email",)
    list_editable = ("is_active",)
    list_filter = ("is_active",)


@admin.register(CuratorProxy)
class CuratorAdmin(RoleProxyAdmin):
    role_value = User.Roles.CURATOR
    role_inlines = (CuratorProfileInline,)

    list_display = (
        "email",
        "display_full_name",
        "display_department",
        "is_active",
    )
    list_display_links = ("email",)
    list_editable = ("is_active",)
    list_filter = ("curator_profile__department", "is_active")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "curator_profile__department",
        )

    @admin.display(description="Кафедра")
    def display_department(self, obj):
        profile = getattr(obj, "curator_profile", None)

        if profile and profile.department:
            return profile.department.name

        return self.get_empty_value_display()


@admin.register(AdminProxy)
class AdminRoleAdmin(RoleProxyAdmin):
    role_value = User.Roles.ADMIN

    list_display = (
        "email",
        "display_full_name",
        "is_active",
    )
    list_display_links = ("email",)
    list_editable = ("is_active",)
    list_filter = ("is_active",)


@admin.register(DirectionHeadProxy)
class DirectionHeadAdmin(RoleProxyAdmin):
    role_value = User.Roles.DIRECTION_HEAD

    list_display = (
        "email",
        "display_full_name",
        "display_specialties",
        "is_active",
    )
    list_display_links = ("email",)
    list_editable = ("is_active",)
    list_filter = ("is_active",)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related(
            "headed_specialties",
        )

    @admin.display(description="Направления")
    def display_specialties(self, obj):
        specialties = obj.headed_specialties.all()

        return ", ".join(
            specialty.code for specialty in specialties
        ) or self.get_empty_value_display()


@admin.register(RectorProxy)
class RectorAdmin(RoleProxyAdmin):
    role_value = User.Roles.RECTOR
    list_display = ("email", "display_full_name", "is_active")
    list_display_links = ("email",)
    list_editable = ("is_active",)
    list_filter = ("is_active",)


@admin.register(DeanProxy)
class DeanAdmin(RoleProxyAdmin):
    role_value = User.Roles.DEAN

    list_display = (
        "email",
        "display_full_name",
        "display_faculties",
        "is_active",
    )
    list_display_links = ("email",)
    list_editable = ("is_active",)
    list_filter = ("is_active",)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related(
            "dean_of_faculties",
        )

    @admin.display(description="Факультеты")
    def display_faculties(self, obj):
        faculties = obj.dean_of_faculties.all()

        return ", ".join(
            faculty.name for faculty in faculties
        ) or self.get_empty_value_display()


class PartnerContactForm(forms.ModelForm):
    class Meta:
        model = PartnerProxy
        fields = ("last_name", "first_name", "middle_name", "phone", "max_contact", "telegram", "additional_contact")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.role = User.Roles.PARTNER
        self.fields["is_active"].initial = False
        self.instance.set_unusable_password()
        self.fields["last_name"].required = True


@admin.register(PartnerProxy)
class PartnerUserAdmin(RoleProxyAdmin):
    role_value = User.Roles.PARTNER
    role_inlines = (PartnerRepresentativeInline,)

    fieldsets = (
        ("Персональная информация", {"fields": ("last_name", "first_name", "middle_name")}),
        ("Контактные данные", {"fields": ("phone", "max_contact", "telegram", "additional_contact")}),
        ("Статус", {"fields": ("is_active",)}),
    )
    add_fieldsets = fieldsets
    list_display = ("display_full_name", "phone", "display_partners", "is_active")
    list_display_links = ("display_full_name",)
    list_editable = ("is_active",)
    search_fields = ("last_name", "first_name", "middle_name", "phone", "partner_roles__partner__name")

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = PartnerContactForm
        return super().get_form(request, obj, **kwargs)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related(
            "partner_roles__partner",
        )

    @admin.display(description="Партнёры")
    def display_partners(self, obj):
        representatives = obj.partner_roles.all()

        return ", ".join(
            representative.partner.name
            for representative in representatives
        ) or self.get_empty_value_display()
