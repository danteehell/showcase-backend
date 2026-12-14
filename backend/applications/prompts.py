from django.db import models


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
