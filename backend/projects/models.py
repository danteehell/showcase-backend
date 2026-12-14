from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator

from users.models import Specialty, Partner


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
        ordering = ["pk"]
        verbose_name = "Организация проекта"
        verbose_name_plural = "Организации проекта"
        constraints = [
            models.UniqueConstraint(fields=["project", "partner", "role"], name="unique_project_partner_role")
        ]
