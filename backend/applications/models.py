from django.db import models

from .approval_models import ApplicationVersion, Approval, ApprovalDecision, Department, DepartmentMember
from .prompts import PromptTexts
from .review_models import ReviewCall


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
