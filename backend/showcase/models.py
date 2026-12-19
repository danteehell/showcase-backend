from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models

from users.models import Specialty, Partner


class LookupBase(models.Model):
    name = models.CharField("название", max_length=200)
    slug = models.SlugField("слаг", max_length=200, unique=True)
    is_active = models.BooleanField("доступна для новых проектов", default=True)
    is_visible_in_filter = models.BooleanField("показывать в фильтре витрины", default=True)
    sort_order = models.PositiveSmallIntegerField("порядок", default=0)

    class Meta:
        abstract = True
        ordering = ("sort_order", "name")

    def __str__(self):
        return self.name


class ProjectType(LookupBase):
    class Meta(LookupBase.Meta):
        verbose_name = "тип проекта"
        verbose_name_plural = "типы проектов"
        constraints = [models.UniqueConstraint(fields=["name"], name="unique_project_type_name")]


class ProjectTheme(LookupBase):
    class Meta(LookupBase.Meta):
        verbose_name = "тематика проекта"
        verbose_name_plural = "тематики проектов"
        constraints = [models.UniqueConstraint(fields=["name"], name="unique_project_theme_name")]


class ProjectLocation(LookupBase):
    class Meta(LookupBase.Meta):
        verbose_name = "локация"
        verbose_name_plural = "локации"
        constraints = [models.UniqueConstraint(fields=["name"], name="unique_project_location_name")]


APPLICATION_FIELDS = ("title", "relevance", "problem", "goal", "tasks", "result")


class ProjectApplication(models.Model):
    class IntakeStatus(models.TextChoices):
        DRAFT = "draft", "Черновик"
        SUBMITTED_BY_AUTHOR = "submitted_by_author", "Отправлено автором"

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

    intake_status = models.CharField(max_length=24, choices=IntakeStatus, null=True, editable=False)
    session_key = models.CharField(max_length=40, db_index=True, null=True, editable=False)
    legacy_number = models.PositiveBigIntegerField(null=True, unique=True, editable=False)
    original_allocation_id = models.PositiveBigIntegerField(null=True, editable=False)
    project = models.OneToOneField(
        "Project", null=True, on_delete=models.SET_NULL,
        related_name="application", editable=False,
    )
    support_kinds = models.JSONField(default=list, blank=True, editable=False)
    support_details = models.TextField(blank=True, editable=False)
    details = models.JSONField("Дополнительные сведения", editable=False, default=dict, blank=True)
    editing_session = models.JSONField(editable=False, default=dict, blank=True)
    selected_profile_ids = models.JSONField(editable=False, default=list)
    submitted_at = models.DateTimeField(null=True, editable=False)

    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="project_applications", verbose_name="Заявитель",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING,
                              verbose_name="Статус")
    rejection_reason_choice = models.CharField(
        max_length=50, choices=RejectionReason.choices, blank=True, null=True,
        verbose_name="Категория отклонения",
    )
    rejection_reason_text = models.TextField(blank=True, null=True,
                                             verbose_name="Комментарий к отклонению")

    title = models.CharField("Название проекта", max_length=300, blank=True, default="")
    short_description = models.TextField("Короткое описание (для карточки)", blank=True, null=True)
    relevance = models.TextField("Актуальность", max_length=1500, blank=True, default="")
    problem = models.TextField("Проблема", max_length=1500, blank=True, default="")
    goal = models.TextField("Цель", max_length=1000, blank=True, default="")
    tasks = models.TextField("Ключевые задачи", max_length=1500, blank=True, default="")
    expected_result = models.TextField("Ожидаемый продуктовый результат",
                                       max_length=1000, blank=True, default="")

    type = models.ForeignKey(
        ProjectType, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="applications", verbose_name="Тип",
    )
    theme = models.ForeignKey(
        ProjectTheme, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="applications", verbose_name="Тематика",
    )
    specialties = models.ManyToManyField(
        Specialty, blank=True, related_name="project_applications",
        verbose_name="Направления подготовки",
    )
    duration = models.CharField("Продолжительность", max_length=20,
                                choices=Duration.choices, blank=True, default="")

    first_name = models.CharField("First Name", max_length=255, blank=True, default="")
    workplace = models.CharField("Место работы", max_length=255, blank=True, default="")
    contact_email = models.EmailField("Электронная почта", max_length=320, blank=True, default="")
    phone = models.CharField("Телефон", max_length=40, blank=True, default="")
    mag_profile = models.URLField("Профиль в МАГ", blank=True, default="")
    telegram_profile = models.URLField("Профиль в Telegram", blank=True, default="")
    preliminary_budget = models.DecimalField(
        "Предварительный бюджет (руб.)", max_digits=15, decimal_places=2,
        null=True, blank=True,
    )

    created_at = models.DateTimeField("Дата подачи", auto_now_add=True)
    updated_at = models.DateTimeField("Дата обновления", auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session_key"], condition=models.Q(intake_status="draft"),
                name="unique_showcase_intake_draft",
            ),
        ]
        verbose_name = "Заявка на проект"
        verbose_name_plural = "Заявки на проекты"
        ordering = ["-created_at"]

    def __str__(self):
        if self.intake_status:
            return f"№{self.application_number} · {self.title}"
        return f"Заявка: {self.title} ({self.get_status_display()})"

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
            "details": {k: v for k, v in self.details.items() if k != "profile_seats"},
        }

    def save(self, *args, **kwargs):
        if self.session_key:
            if self._state.adding:
                self.intake_status = self.intake_status or self.IntakeStatus.DRAFT
                if self.session_key.startswith("user:"):
                    self.applicant_id = int(self.session_key.split(":")[1])
            changed = kwargs.get("update_fields")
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

    def clean(self):
        super().clean()
        errors = {}
        if self.status == self.Status.REJECTED:
            if not self.rejection_reason_choice:
                errors["rejection_reason_choice"] = "Необходимо выбрать категорию отклонения."
            if (self.rejection_reason_choice == self.RejectionReason.OTHER
                    and not (self.rejection_reason_text or "").strip()):
                errors["rejection_reason_text"] = "Необходимо указать комментарий к отклонению."
        if errors:
            raise ValidationError(errors)


class ProjectQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True)


class Project(models.Model):
    objects = ProjectQuerySet.as_manager()
    is_published = models.BooleanField("Опубликован", default=False, editable=False)

    class Duration(models.TextChoices):
        ONE_SEMESTER = "one_semester", "1 семестр"
        ACADEMIC_YEAR = "academic_year", "Учебный год"

    title = models.CharField("Название проекта", max_length=300)
    short_description = models.TextField("Короткое описание (для карточки)", blank=True, null=True)
    relevance = models.TextField("Актуальность", blank=True)
    problem = models.TextField("Проблема", blank=True)
    goal = models.TextField("Цель", blank=True)
    tasks = models.TextField("Ключевые задачи", blank=True)
    expected_result = models.TextField("Ожидаемый продуктовый результат", blank=True)

    type = models.ForeignKey(
        ProjectType, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="projects", verbose_name="Тип",
    )
    theme = models.ForeignKey(
        ProjectTheme, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="projects", verbose_name="Тематика",
    )
    specialties = models.ManyToManyField(
        Specialty, blank=True, related_name="projects",
        verbose_name="Направления подготовки",
    )

    first_name = models.CharField("First Name", max_length=255, blank=True, default="")
    workplace = models.CharField("Место работы", max_length=255, blank=True, default="")
    contact_email = models.EmailField("Электронная почта", max_length=320, blank=True, default="")
    phone = models.CharField("Телефон", max_length=40, blank=True, default="")
    mag_profile = models.URLField("Профиль в МАГ", blank=True, default="")
    telegram_profile = models.URLField("Профиль в Telegram", blank=True, default="")
    preliminary_budget = models.DecimalField(
        "Предварительный бюджет (руб.)", max_digits=15, decimal_places=2,
        null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(10**12)],
    )

    support_kinds = models.JSONField("Виды поддержки", default=list, blank=True)
    support_details = models.TextField("Пояснение к поддержке", blank=True, max_length=3000)

    location = models.ForeignKey(
        ProjectLocation, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="projects", verbose_name="Локация",
    )
    location_address = models.CharField("Адрес", max_length=300, blank=True, null=True)
    courses = ArrayField(
        models.PositiveSmallIntegerField(
            validators=[MinValueValidator(1), MaxValueValidator(6)],
        ),
        default=list, blank=True,
        verbose_name="Курсы студентов",
    )

    curator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        limit_choices_to={"role": "curator"},
        related_name="curated_projects", verbose_name="Куратор",
    )
    internship = models.BooleanField("Стажировка", default=False)
    spots_remaining = models.PositiveIntegerField("Квота мест", default=0)
    duration = models.CharField("Продолжительность", max_length=20,
                                choices=Duration.choices, blank=True, default="")

    created_at = models.DateTimeField("Дата создания", auto_now_add=True)
    updated_at = models.DateTimeField("Дата обновления", auto_now=True)
    is_active = models.BooleanField("Доступен", default=True)

    class Meta:
        verbose_name = "Проект"
        verbose_name_plural = "Проекты"

    def __str__(self):
        return self.title

    @property
    def partner(self):
        return next(
            (link.partner for link in self.organizations.all()
             if link.role == ProjectPartner.Role.PARTNER),
            None,
        )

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
        if self.curator and self.curator.role != "curator":
            raise ValidationError({"curator": "Пользователь должен иметь роль куратора."})

    @classmethod
    def get_total_count(cls):
        return cls.objects.published().count()

    @classmethod
    def get_active_count(cls):
        return cls.objects.published().filter(is_active=True).count()

    @classmethod
    def get_available_count(cls):
        return cls.objects.published().filter(is_active=True, spots_remaining__gt=0).count()


class ProjectPartner(models.Model):
    class Role(models.TextChoices):
        PARTNER = "partner", "Партнёр"
        CUSTOMER = "customer", "Заказчик"

    project = models.ForeignKey(Project, related_name="organizations", on_delete=models.CASCADE)
    partner = models.ForeignKey(Partner, on_delete=models.PROTECT, verbose_name="Организация")
    role = models.CharField("Роль", max_length=12, choices=Role)

    class Meta:
        ordering = ["pk"]
        verbose_name = "Организация проекта"
        verbose_name_plural = "Организации проекта"
        constraints = [
            models.UniqueConstraint(fields=["project", "partner", "role"],
                                    name="unique_project_partner_role"),
        ]


class BaseListItem(models.Model):
    TYPES = [
        ("tasks", "Основные задачи"),
        ("technologies", "Технологии"),
    ]
    type = models.CharField("Тип элемента", max_length=50, choices=TYPES)
    text = models.TextField("Текст")

    class Meta:
        abstract = True


class ProjectListItem(BaseListItem):
    project = models.ForeignKey(
        "showcase.Project", on_delete=models.CASCADE,
        related_name="list_items", verbose_name="Проект",
    )

    def __str__(self):
        return f"{self.project.title} - {self.get_type_display()}"


class ProjectEnrollment(models.Model):
    project = models.ForeignKey(
        "showcase.Project", on_delete=models.CASCADE,
        related_name="enrollments", verbose_name="Проект",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="project_enrollments",
        limit_choices_to={"role": "student"},
        verbose_name="Студент",
    )
    created_at = models.DateTimeField("Дата записи", auto_now_add=True)

    class Meta:
        verbose_name = "Запись на проект"
        verbose_name_plural = "Записи на проекты"
        constraints = [
            models.UniqueConstraint(fields=["student", "project"],
                                    name="unique_student_project_enrollment"),
        ]

    def __str__(self):
        return f"{self.student} -> {self.project}"

    def clean(self):
        super().clean()
        if self.student_id and self.student.role != "student":
            raise ValidationError({"student": "Записываться на проекты могут только студенты."})