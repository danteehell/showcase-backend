import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Department(models.Model):
    name = models.CharField("название", max_length=160, unique=True)
    active = models.BooleanField("принимает заявки", default=True)

    class Meta:
        ordering = ("name",)
        verbose_name = "профильное подразделение"
        verbose_name_plural = "профильные подразделения"

    def __str__(self):
        return self.name


class DepartmentMember(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="сотрудник", on_delete=models.CASCADE)
    department = models.ForeignKey(Department, verbose_name="подразделение", on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("user", "department"), name="unique_department_member")]
        verbose_name = "сотрудник подразделения"
        verbose_name_plural = "сотрудники подразделений"


class Approval(models.Model):
    def has_academic_year(self):
        return self.versions.get(number=self.number).details.get("project", {}).get("duration") == "academic_year"

    class Stage(models.TextChoices):
        ARCHIVE = "archive", "Архив"
        CPD = "cpd", "ЦПД"
        DEPARTMENT = "department", "Руководитель направления"
        RECTORATE = "rectorate", "Ректорат"
        RETURNED = "returned", "На доработке у автора"
        REJECTED = "rejected", "Отклонено"
        APPROVED = "approved", "Согласовано"

    application = models.OneToOneField("showcase.ProjectApplication", on_delete=models.PROTECT, related_name="approval")
    stage = models.CharField("этап", max_length=16, choices=Stage, default=Stage.ARCHIVE, db_index=True)
    number = models.PositiveIntegerField("текущая версия", default=0)
    department = models.ForeignKey(Department, verbose_name="подразделение", null=True, blank=True, on_delete=models.PROTECT)
    direction = models.ForeignKey("users.Specialty", null=True, on_delete=models.PROTECT)
    head = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    agreed = models.JSONField(default=dict, blank=True)
    author_email = models.EmailField(blank=True)
    revision_draft = models.ForeignKey("showcase.ProjectApplication", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    link_requested_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "согласование заявки"
        verbose_name_plural = "согласование заявок"
        ordering = ("-application_id",)

    def __str__(self):
        return str(self.application)


class ApplicationVersion(models.Model):
    # CPD edits retain the author's contacts and their confirmed matches.
    author_version = models.ForeignKey("self", null=True, editable=False, on_delete=models.PROTECT, related_name="+")
    approval = models.ForeignKey(Approval, on_delete=models.PROTECT, related_name="versions")
    source = models.ForeignKey("showcase.ProjectApplication", on_delete=models.PROTECT, related_name="submitted_versions")
    number = models.PositiveIntegerField()
    catalog = models.JSONField(default=dict)
    fields = models.JSONField()
    details = models.JSONField()
    selected_profile_ids = models.JSONField()
    author_reply = models.TextField(blank=True)
    submitted_at = models.DateTimeField()

    class Meta:
        ordering = ("-number",)
        constraints = [models.UniqueConstraint(fields=("approval", "number"), name="unique_application_version")]

    def __str__(self):
        return f"№{self.approval.application.application_number}, версия {self.number}"


class ApprovalDecision(models.Model):
    class Action(models.TextChoices):
        ENQUEUE = "enqueue", "Передать из архива в ЦПД"
        APPROVE = "approve", "Одобрить"
        RETURN = "return", "Вернуть на доработку"
        REJECT = "reject", "Окончательно отклонить"

    version = models.ForeignKey(ApplicationVersion, on_delete=models.PROTECT, related_name="decisions")
    stage = models.CharField(max_length=16, choices=Approval.Stage)
    action = models.CharField(max_length=12, choices=Action)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    actor_name = models.CharField(max_length=150)
    reason = models.TextField(blank=True)
    department = models.ForeignKey(Department, null=True, on_delete=models.PROTECT)
    changes = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def changed_fields(self):
        labels = {"type": "тип", "theme": "тематика", "duration": "срок", "seats": "число мест", "quotas": "квоты"}
        return [label for key, label in labels.items() if key in self.changes and self.version.author_version_id]

    class Meta:
        ordering = ("created_at", "pk")


class ContactMatch(models.Model):
    detached_names = models.JSONField(default=dict, editable=False, blank=True)

    class Target(models.TextChoices):
        BOTH = "both", "Заявитель и кандидат"
        APPLICANT = "applicant", "Заявитель"
        LEADER = "leader", "Кандидат в руководители"

    target = models.CharField(max_length=12, choices=Target, editable=False)
    version = models.ForeignKey(ApplicationVersion, on_delete=models.PROTECT, related_name="contacts")
    actor = models.ForeignKey("users.User", on_delete=models.PROTECT, related_name="+")
    applicant = models.ForeignKey("users.User", null=True, on_delete=models.PROTECT, related_name="+")
    leader = models.ForeignKey("users.User", null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class OrganizationMatch(models.Model):
    detached_name = models.CharField(max_length=200, blank=True, editable=False)

    version = models.ForeignKey(ApplicationVersion, on_delete=models.PROTECT, related_name="organizations")
    actor = models.ForeignKey("users.User", on_delete=models.PROTECT)
    position = models.PositiveIntegerField()
    alias = models.CharField(max_length=200, db_index=True)
    partner = models.ForeignKey("users.Partner", null=True, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class PromptTexts(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    review = models.TextField()
    editing = models.TextField()
    editing_follow_up = models.TextField()
    profile_matcher = models.TextField()
    profiles = models.TextField()

    class Meta:
        db_table = "prompts"
        verbose_name = "набор промптов"
        verbose_name_plural = "промпты"
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="single_prompt_row")]

    def __str__(self):
        return "Проверка заявки и подбор направлений"


class ReviewCall(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Выполняется"
        SUCCESS = "success", "Успешно"
        ERROR = "error", "Ошибка"

    application = models.ForeignKey("showcase.ProjectApplication", on_delete=models.CASCADE, related_name="llm_calls")
    stage = models.CharField(max_length=24, default="review")
    status = models.CharField(max_length=12, choices=Status, default=Status.RUNNING)
    operation_key = models.UUIDField(default=uuid.uuid4)
    provider = models.CharField(max_length=255)
    model = models.CharField(max_length=255)
    application_fields = models.JSONField()
    request = models.JSONField()
    response = models.TextField(null=True)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True)
    input_tokens = models.PositiveBigIntegerField(null=True)
    output_tokens = models.PositiveBigIntegerField(null=True)
    cache_read_tokens = models.PositiveBigIntegerField("Cached input tokens", null=True)
    cost_usd = models.DecimalField(max_digits=24, decimal_places=12, null=True)

    class Meta:
        db_table = "llm_calls"
        verbose_name = "вызов ИИ"
        verbose_name_plural = "вызовы ИИ"
        constraints = [
            models.UniqueConstraint(fields=["application", "stage", "operation_key"], name="unique_llm_operation"),
            models.UniqueConstraint(fields=["application", "stage"], condition=models.Q(status="running"), name="one_running_llm_stage"),
        ]

    def __str__(self):
        return f"№{self.pk} · {self.stage}"
