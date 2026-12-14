from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from users.models import User
from applications.models import Application, Approval, ApplicationVersion, ApprovalDecision


class QueueTests(TestCase):
    def setUp(self):
        self.cpd, self.head, self.other, self.rector, self.curator = [
            User.objects.create_user(email=f"{i}@example.test", role=role)
            for i, role in enumerate(["admin", "direction_head", "direction_head", "rector", "curator"])
        ]
        app = Application.objects.create(session_key="test", title="Контрольная тема", status="submitted_by_author")
        self.case = Approval.objects.create(application=app, stage="department", head=self.head, number=1)
        self.version = ApplicationVersion.objects.create(
            approval=self.case, source=app, number=1, fields=app.fields, details={},
            selected_profile_ids=[], submitted_at=timezone.now(),
        )
        self.url = reverse("admin:applications_approval_change", args=[self.case.pk])
        self.queue = reverse("admin:applications_approval_changelist")

    def test_visibility(self):
        for user in (self.cpd, self.head, self.other, self.rector, self.curator):
            self.client.force_login(user)
            allowed = user in (self.cpd, self.head)
            response = self.client.get(self.queue)
            if user == self.curator:
                self.assertEqual(response.status_code, 403)
            else:
                self.assertEqual(response.context["cl"].result_count, int(allowed))
            self.assertEqual(self.client.get(self.url).status_code, 200 if allowed else 404)
            if allowed:
                self.assertContains(self.client.get(self.url), "Контрольная тема")
                self.assertContains(self.client.get(self.queue, {"q": "Контрольная"}), "Контрольная тема")
            if user != self.head:
                self.assertIn(self.client.post(self.url).status_code, (403, 404))
        self.assertFalse(ApprovalDecision.objects.exists())
