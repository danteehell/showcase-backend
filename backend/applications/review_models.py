import uuid

from django.db import models
from django.utils import timezone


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
