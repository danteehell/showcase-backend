from django.core.validators import MinValueValidator, MaxValueValidator
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from users.models import Specialty, Partner


class FilterCategory(models.Model):
    name = models.CharField(
        max_length=100,
        unique=True,
        verbose_name="Название категории",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Активна",
    )

    class Meta:
        verbose_name = "Категория фильтра"
        verbose_name_plural = "Категории фильтров"

    def __str__(self):
        return self.name


class FilterOption(models.Model):
    category = models.ForeignKey(
        FilterCategory,
        on_delete=models.CASCADE,
        related_name="options",
        verbose_name="Категория",
    )
    name = models.CharField(
        max_length=200,
        verbose_name="Опция фильтра",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Активна",
    )

    class Meta:
        verbose_name = "Опция фильтра"
        verbose_name_plural = "Опции фильтров"
        constraints = [
            models.UniqueConstraint(
                fields=["category", "name"],
                name="unique_filter_option_per_category",
            )
        ]

    def __str__(self):
        return f"{self.category.name} - {self.name}"


APPLICATION_FIELDS = ("title", "relevance", "problem", "goal", "tasks", "result")


class ProjectApplication(models.Model):
    class IntakeStatus(models.TextChoices):
        DRAFT = "draft", "Черновик"
        SUBMITTED_BY_AUTHOR = "submitted_by_author", "Отправлено автором"

    # NULL distinguishes the original showcase API from the public intake workflow.
    intake_status = models.CharField(max_length=24, choices=IntakeStatus, null=True, editable=False)
    session_key = models.CharField(max_length=40, db_index=True, null=True, editable=False)
    legacy_number = models.PositiveBigIntegerField(null=True, unique=True, editable=False)
    original_allocation_id = models.PositiveBigIntegerField(null=True, editable=False)
    project = models.OneToOneField(
        "Project", null=True, on_delete=models.SET_NULL, related_name="application", editable=False,
    )
    support_kinds = models.JSONField(default=list, blank=True, editable=False)
    support_details = models.TextField(blank=True, editable=False)
    details = models.JSONField("Дополнительные сведения", editable=False, default=dict, blank=True)
    editing_session = models.JSONField(editable=False, default=dict, blank=True)
    selected_profile_ids = models.JSONField(editable=False, default=list)
    submitted_at = models.DateTimeField(null=True, editable=False)

    @property
    def application_number(self):
        return self.legacy_number or self.pk

    @property
    def allocation_key(self):
        return self.original_allocation_id or self.pk

    @property
    def result(self):
        return self.expected_result

    @result.setter
    def result(self, value):
        self.expected_result = value

    def save(self, *args, **kwargs):
        if self.session_key:
            if self._state.adding:
                self.intake_status = self.intake_status or self.IntakeStatus.DRAFT
                if self.session_key.startswith("user:"):
                    self.applicant_id = int(self.session_key.split(":")[1])
            changed = kwargs.get("update_fields")
            # A later full save must not overwrite the plan confirmed by CPD.
            sync_details = (
                self.intake_status == self.IntakeStatus.DRAFT if changed is None
                else "details" in changed
            )
            if self._state.adding or sync_details:
                from .catalog import intake_values
                values = intake_values(self.details)
                for key, value in values.items():
                    setattr(self, key, value)
                if changed is not None:
                    changed = {*changed, *values}
            if changed is not None:
                kwargs["update_fields"] = {"expected_result" if f == "result" else f for f in changed}
        super().save(*args, **kwargs)

    @property
    def submitted_version(self):
        return self.submitted_versions.first()

    @property
    def fields(self):
        return {name: getattr(self, name) for name in APPLICATION_FIELDS}

    def update_fields(self, fields):
        for name, value in fields.items():
            setattr(self, name, value)
        self.save(update_fields=[*fields, "updated_at"])

    def as_draft(self):
        return {
            "id": self.pk,
            "status": self.intake_status,
            "fields": self.fields,
            "details": {key: value for key, value in self.details.items() if key != "profile_seats"},
        }

    class Status(models.TextChoices):
        PENDING = "pending", "На рассмотрении"
        APPROVED = "approved", "Одобрена"
        REJECTED = "rejected", "Отклонена"

    class RejectionReason(models.TextChoices):
        INCOMPLETE = "incomplete", "Неполные или некорректные данные"
        DUPLICATE = "duplicate", "Дублирующая заявка"
        NO_BUDGET = "no_budget", "Нет свободных мест / бюджета"
        OUT_OF_SCOPE = "out_of_scope", "Не соответствует тематике"
        OTHER = "other", "Другая причина"

    class Duration(models.TextChoices):
        ONE_SEMESTER = "one_semester", "1 семестр"
        ACADEMIC_YEAR = "academic_year", "Учебный год"

    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True, on_delete=models.PROTECT,
        related_name="project_applications",
        verbose_name="Заявитель",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="Статус",
    )
    rejection_reason_choice = models.CharField(
        max_length=50,
        choices=RejectionReason.choices,
        blank=True,
        null=True,
        verbose_name="Категория отклонения",
    )
    rejection_reason_text = models.TextField(
        blank=True,
        null=True,
        verbose_name="Комментарий к отклонению",
    )

    title = models.CharField(
        max_length=300,
        blank=True,
        default="",
        verbose_name="Название проекта",
    )
    short_description = models.TextField(
        blank=True,
        null=True,
        verbose_name="Короткое описание (для карточки)",
    )
    relevance = models.TextField(
        max_length=1500,
        blank=True,
        default="",
        verbose_name="Актуальность",
    )
    problem = models.TextField(
        max_length=1500,
        blank=True,
        default="",
        verbose_name="Проблема",
    )
    goal = models.TextField(
        max_length=1000,
        blank=True,
        default="",
        verbose_name="Цель",
    )
    tasks = models.TextField(
        max_length=1500,
        blank=True,
        default="",
        verbose_name="Ключевые задачи",
    )
    expected_result = models.TextField(
        max_length=1000,
        blank=True,
        default="",
        verbose_name="Ожидаемый продуктовый результат",
    )
    type = models.ForeignKey(
        FilterOption,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applications_as_type",
        limit_choices_to={"category__name": "Тип"},
        verbose_name="Тип",
    )
    theme = models.ForeignKey(
        FilterOption,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applications_as_theme",
        limit_choices_to={"category__name": "Тематика"},
        verbose_name="Тематика",
    )
    specialties = models.ManyToManyField(
        Specialty,
        blank=True,
        related_name="project_applications",
        verbose_name="Направления подготовки",
    )
    duration = models.CharField(
        max_length=20,
        choices=Duration.choices,
        blank=True,
        default="",
        verbose_name="Продолжительность",
    )

    first_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="First Name",
    )
    workplace = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Место работы",
    )
    contact_email = models.EmailField(
        max_length=320,
        blank=True,
        default="",
        verbose_name="Электронная почта",
    )
    phone = models.CharField(
        max_length=40,
        blank=True,
        default="",
        verbose_name="Телефон",
    )
    mag_profile = models.URLField(
        blank=True,
        default="",
        verbose_name="Профиль в МАГ",
    )
    telegram_profile = models.URLField(
        blank=True,
        default="",
        verbose_name="Профиль в Telegram",
    )
    preliminary_budget = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="Предварительный бюджет (руб.)",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата подачи",
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Дата обновления",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session_key"], condition=models.Q(intake_status="draft"),
                                    name="unique_showcase_intake_draft"),
        ]
        verbose_name = "Заявка на проект"
        verbose_name_plural = "Заявки на проекты"
        ordering = ["-created_at"]

    def __str__(self):
        if self.intake_status:
            return f"№{self.application_number} · {self.title}"
        return f"Заявка: {self.title} ({self.get_status_display()})"

    def clean(self):
        super().clean()

        errors = {}

        if self.status == self.Status.REJECTED:
            if not self.rejection_reason_choice:
                errors["rejection_reason_choice"] = (
                    "Необходимо выбрать категорию отклонения."
                )

            if (
                self.rejection_reason_choice == self.RejectionReason.OTHER
                and not (self.rejection_reason_text or "").strip()
            ):
                errors["rejection_reason_text"] = (
                    "Необходимо указать комментарий к отклонению."
                )

        if self.type and self.type.category.name != "Тип":
            errors["type"] = "Выберите опцию из категории «Тип»."

        if self.theme and self.theme.category.name != "Тематика":
            errors["theme"] = "Выберите опцию из категории «Тематика»."

        if errors:
            raise ValidationError(errors)


class ProjectQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True)


class Project(models.Model):
    objects = ProjectQuerySet.as_manager()
    is_published = models.BooleanField(default=False, editable=False, verbose_name="Опубликован")

    class Duration(models.TextChoices):
        ONE_SEMESTER = "one_semester", "1 семестр"
        ACADEMIC_YEAR = "academic_year", "Учебный год"

    title = models.CharField(
        max_length=300,
        verbose_name="Название проекта",
    )
    short_description = models.TextField(
        blank=True,
        null=True,
        verbose_name="Короткое описание (для карточки)",
    )
    relevance = models.TextField(
        blank=True,
        verbose_name="Актуальность",
    )
    problem = models.TextField(
        blank=True,
        verbose_name="Проблема",
    )
    goal = models.TextField(
        blank=True,
        verbose_name="Цель",
    )
    tasks = models.TextField(
        blank=True,
        verbose_name="Ключевые задачи",
    )
    expected_result = models.TextField(
        blank=True,
        verbose_name="Ожидаемый продуктовый результат",
    )
    type = models.ForeignKey(
        "showcase.FilterOption",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects_as_type",
        limit_choices_to={"category__name": "Тип"},
        verbose_name="Тип",
    )
    theme = models.ForeignKey(
        "showcase.FilterOption",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects_as_theme",
        limit_choices_to={"category__name": "Тематика"},
        verbose_name="Тематика",
    )
    specialties = models.ManyToManyField(
        Specialty,
        blank=True,
        related_name="projects",
        verbose_name="Направления подготовки",
    )

    first_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="First Name",
    )
    workplace = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Место работы",
    )
    contact_email = models.EmailField(
        blank=True,
        default="",
        verbose_name="Электронная почта",
    )
    phone = models.CharField(
        max_length=30,
        blank=True,
        default="",
        verbose_name="Телефон",
    )
    mag_profile = models.URLField(
        blank=True,
        default="",
        verbose_name="Профиль в МАГ",
    )
    telegram_profile = models.URLField(
        blank=True,
        default="",
        verbose_name="Профиль в Telegram",
    )
    preliminary_budget = models.DecimalField(
        max_digits=15,
        validators=[MinValueValidator(0), MaxValueValidator(10**12)],
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="Предварительный бюджет (руб.)",
    )

    support_kinds = models.JSONField(default=list, blank=True, verbose_name="Виды поддержки")
    support_details = models.TextField(blank=True, max_length=3000, verbose_name="Пояснение к поддержке")

    campus = models.ForeignKey(
        "showcase.FilterOption",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects_as_campus",
        limit_choices_to={"category__name": "Локация"},
        verbose_name="Локация",
    )
    location_address = models.CharField(
        max_length=300,
        blank=True,
        null=True,
        verbose_name="Адрес",
    )
    courses = models.ManyToManyField(
        "showcase.FilterOption",
        blank=True,
        related_name="projects_as_course",
        limit_choices_to={"category__name": "Курс"},
        verbose_name="Курсы студентов",
    )
    difficulty = models.ForeignKey(
        "showcase.FilterOption",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects_as_difficulty",
        limit_choices_to={"category__name": "Сложность"},
        verbose_name="Сложность",
    )
    @property
    def partner(self):
        return next((link.partner for link in self.organizations.all()
                     if link.role == ProjectPartner.Role.PARTNER), None)

    curator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"role": "curator"},
        related_name="curated_projects",
        verbose_name="Куратор",
    )
    internship = models.BooleanField(
        default=False,
        verbose_name="Стажировка",
    )
    spots_remaining = models.PositiveIntegerField(
        default=0,
        verbose_name="Квота мест",
    )
    duration = models.CharField(
        max_length=20,
        choices=Duration.choices,
        blank=True,
        default="",
        verbose_name="Продолжительность",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата создания",
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Дата обновления",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Доступен",
    )

    class Meta:
        db_table = "showcase_project"
        verbose_name = "Проект"
        verbose_name_plural = "Проекты"

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        if fields is None or "support_kinds" in fields:
            if self._state.adding and self.internship and "internships" not in self.support_kinds:
                self.support_kinds = [*self.support_kinds, "internships"]
            self.internship = "internships" in self.support_kinds
            if fields is not None:
                kwargs["update_fields"] = {*fields, "internship"}
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()

        errors = {}

        expected_categories = {
            "type": "Тип",
            "theme": "Тематика",
            "campus": "Локация",
            "difficulty": "Сложность",
        }

        for field, category_name in expected_categories.items():
            option = getattr(self, field)

            if option and option.category.name != category_name:
                errors[field] = (
                    f"Выберите опцию из категории «{category_name}»."
                )

        if self.curator and self.curator.role != "curator":
            errors["curator"] = "Пользователь должен иметь роль куратора."

        if errors:
            raise ValidationError(errors)

    @classmethod
    def get_total_count(cls):
        return cls.objects.published().count()

    @classmethod
    def get_active_count(cls):
        return cls.objects.published().filter(is_active=True).count()

    @classmethod
    def get_available_count(cls):
        return cls.objects.published().filter(
            is_active=True,
            spots_remaining__gt=0,
        ).count()


class ProjectPartner(models.Model):
    class Role(models.TextChoices):
        PARTNER = "partner", "Партнёр"
        CUSTOMER = "customer", "Заказчик"

    project = models.ForeignKey(Project, related_name="organizations", on_delete=models.CASCADE)
    partner = models.ForeignKey(Partner, on_delete=models.PROTECT, verbose_name="Организация")
    role = models.CharField(max_length=12, choices=Role, verbose_name="Роль")

    class Meta:
        db_table = "projects_projectpartner"
        ordering = ["pk"]
        verbose_name = "Организация проекта"
        verbose_name_plural = "Организации проекта"
        constraints = [
            models.UniqueConstraint(fields=["project", "partner", "role"], name="unique_project_partner_role")
        ]


class BaseListItem(models.Model):
    TYPES = [
        ("tasks", "Основные задачи"),
        ("technologies", "Технологии"),
    ]

    type = models.CharField(
        max_length=50,
        choices=TYPES,
        verbose_name="Тип элемента",
    )
    text = models.TextField(
        verbose_name="Текст",
    )

    class Meta:
        abstract = True


class ProjectListItem(BaseListItem):
    project = models.ForeignKey(
        "showcase.Project",
        on_delete=models.CASCADE,
        related_name="list_items",
        verbose_name="Проект",
    )

    def __str__(self):
        return f"{self.project.title} - {self.get_type_display()}"


class ProjectEnrollment(models.Model):
    project = models.ForeignKey(
        "showcase.Project",
        on_delete=models.CASCADE,
        related_name="enrollments",
        verbose_name="Проект",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="project_enrollments",
        limit_choices_to={"role": "student"},
        verbose_name="Студент",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата записи",
    )

    class Meta:
        verbose_name = "Запись на проект"
        verbose_name_plural = "Записи на проекты"
        constraints = [
            models.UniqueConstraint(
                fields=["student", "project"],
                name="unique_student_project_enrollment",
            )
        ]

    def __str__(self):
        return f"{self.student} -> {self.project}"

    def clean(self):
        super().clean()

        if self.student_id and self.student.role != "student":
            raise ValidationError(
                {"student": "Записываться на проекты могут только студенты."}
            )