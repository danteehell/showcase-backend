from django.core.validators import MinLengthValidator
from django.db import models, transaction

from projects.service import save_intake

from .approval_models import ApplicationVersion, Approval, ApprovalDecision, Department, DepartmentMember
from .prompts import PromptTexts
from .review_models import ReviewCall


APPLICATION_FIELDS = ("title", "relevance", "problem", "goal", "tasks", "result")


class Application(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        SUBMITTED_BY_AUTHOR = "submitted_by_author", "Отправлено автором"

    original_allocation_id = models.PositiveBigIntegerField(null=True, editable=False)

    @property
    def allocation_key(self):
        return self.original_allocation_id or self.pk

    owner = models.ForeignKey("users.User", null=True, on_delete=models.PROTECT)
    project = models.OneToOneField("projects.Project", on_delete=models.PROTECT)

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self._state.adding and self.session_key.startswith("user:"):
            self.owner_id = int(self.session_key.split(":")[1])
        changed = kwargs.get("update_fields")
        if not changed or set(changed).intersection((*APPLICATION_FIELDS, "details")):
            self.project = save_intake(self.project_id, self.fields, self.details)
        super().save(*args, **kwargs)

    session_key = models.CharField(max_length=40, db_index=True)
    status = models.CharField(max_length=24, choices=Status, default=Status.DRAFT)
    title = models.CharField(
        "Название проекта", max_length=80, validators=[MinLengthValidator(5)]
    )
    relevance = models.TextField(
        "Актуальность", max_length=1500, validators=[MinLengthValidator(50)]
    )
    problem = models.TextField(
        "Проблема", max_length=1500, validators=[MinLengthValidator(50)]
    )
    goal = models.TextField(
        "Цель", max_length=1000, validators=[MinLengthValidator(50)]
    )
    tasks = models.TextField(
        "Ключевые задачи", max_length=1500, validators=[MinLengthValidator(50)]
    )
    result = models.TextField(
        "Ожидаемый продуктовый результат",
        max_length=1000,
        validators=[MinLengthValidator(50)],
    )
    details = models.JSONField("Дополнительные сведения", default=dict, blank=True)
    editing_session = models.JSONField(default=dict, blank=True)
    selected_profile_ids = models.JSONField(default=list)
    submitted_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "applications"
        verbose_name = "заявка"
        verbose_name_plural = "заявки"
        constraints = [
            models.UniqueConstraint(
                fields=["session_key"],
                condition=models.Q(status="draft"),
                name="one_draft_per_session",
            )
        ]

    @property
    def submitted_version(self):
        return self.submitted_versions.first()

    def __str__(self):
        return f"№{self.pk} · {self.title}"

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
            "status": self.status,
            "fields": self.fields,
            "details": self.details,
        }


class ContactMatch(models.Model):
    version = models.ForeignKey(ApplicationVersion, on_delete=models.PROTECT, related_name="contacts")
    actor = models.ForeignKey("users.User", on_delete=models.PROTECT, related_name="+")
    applicant = models.ForeignKey("users.User", null=True, on_delete=models.PROTECT, related_name="+")
    leader = models.ForeignKey("users.User", null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class OrganizationMatch(models.Model):
    version = models.ForeignKey(ApplicationVersion, on_delete=models.PROTECT, related_name="organizations")
    actor = models.ForeignKey("users.User", on_delete=models.PROTECT)
    position = models.PositiveIntegerField()
    alias = models.CharField(max_length=200, db_index=True)
    partner = models.ForeignKey("users.Partner", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
