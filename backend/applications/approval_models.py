from django.conf import settings
from django.db import models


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
    class Stage(models.TextChoices):
        ARCHIVE = "archive", "Архив"
        CPD = "cpd", "ЦПД"
        DEPARTMENT = "department", "Руководитель направления"
        RECTORATE = "rectorate", "Ректор"
        RETURNED = "returned", "На доработке у автора"
        REJECTED = "rejected", "Отклонена"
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

    class Meta:
        ordering = ("created_at", "pk")
