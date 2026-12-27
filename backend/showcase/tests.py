import json
from pathlib import Path

from rest_framework.test import APITestCase

from tasks.models import Task
from users.models import User

from .models import Project, ProjectEnrollment


class ProjectIntegrationBaselineTests(APITestCase):
    def test_existing_project_task_and_student_enrollment(self):
        project = Project.objects.create(pk=7101, is_published=True, title="Контрольный проект", spots_remaining=3)
        task = Task.objects.create(pk=7102, project=project, title="Контрольная задача")
        student = User.objects.create_user(pk=7103, email="student@example.test")
        listing = self.client.get("/api/v1/showcase/projects/")
        self.assertEqual(listing.status_code, 200)
        payload = listing.json()
        card, = payload["data"]
        for field in ("created_at", "updated_at"):
            self.assertTrue(card.pop(field))
        fixture = Path(__file__).with_name("tests_data") / "project_list.json"
        expected = json.loads(fixture.read_text(encoding="utf-8"))
        for key in ("first_name", "workplace", "phone", "contact_email", "mag_profile",
                    "telegram_profile", "preliminary_budget"):
            expected["data"][0].pop(key)
        self.assertEqual(payload, expected)

        self.client.force_authenticate(student)
        url = "/api/v1/showcase/projects/enroll/"
        response = self.client.post(url, {"project_id": project.pk}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        enrollment = ProjectEnrollment.objects.get(pk=response.json()["enrollment_id"])
        self.assertEqual((enrollment.project_id, enrollment.student_id), (7101, 7103))
        self.assertEqual(response.json()["project_id"], 7101)
        self.assertEqual(self.client.post(url, {"project_id": project.pk}, format="json").status_code, 409)
        enrolled = self.client.get(url)
        self.assertEqual(enrolled.status_code, 200)
        enrolled_card = enrolled.json()
        for field in ("created_at", "updated_at"):
            self.assertTrue(enrolled_card.pop(field))
        self.assertEqual(enrolled_card, {**card, "spots_remaining": 2})
        task.refresh_from_db()
        self.assertEqual((task.pk, task.project_id), (7102, 7101))

    def test_project_uses_current_applicant_contacts(self):
        from django.urls import reverse
        from .models import ProjectApplication

        user = User.objects.create_user(email="person@example.test", first_name="Анна", phone="123456789")
        project = Project.objects.create(title="Пример", is_published=True, applicant=user)
        ProjectApplication.objects.create(project=project, applicant=user, title=project.title,
                                          details={"applicant": {"name": "Старое имя", "phone": "987654321"}})
        self.client.force_login(User.objects.create_user(email="manager@example.test", role="admin"))
        page = self.client.get(reverse("admin:showcase_project_change", args=[project.pk]))
        self.assertContains(page, "Анна")
        self.assertContains(page, "123456789")
        self.assertNotContains(page, "Старое имя")
        self.assertNotContains(page, "987654321")

    def test_private_project(self):
        draft = Project.objects.create(title="Draft", spots_remaining=1)
        Project.objects.create(title="Hidden", is_published=True, is_active=False)
        root = "/api/v1/showcase/"
        self.assertEqual(self.client.get(root + "projects/").json()["data"], [])
        self.assertEqual(self.client.get(f"{root}projects-viewset/{draft.pk}/").status_code, 404)
        self.client.force_authenticate(User.objects.create_user(email="guest@example.test"))
        response = self.client.post(root + "projects/enroll/", {"project_id": draft.pk})
        self.assertEqual(response.status_code, 404)

    def test_private_support(self):
        for amount in (0, 10**12):
            project = Project.objects.create(
                title="Budget", preliminary_budget=amount,
                support_kinds=["classes", "software"], support_details="Details",
            )
            project.refresh_from_db()
            self.assertEqual(project.preliminary_budget, amount)
            self.assertEqual(project.support_kinds, ["classes", "software"])
            self.assertEqual(project.support_details, "Details")

    def test_organizations(self):
        from users.models import Partner

        project = Project.objects.create(title="Team")
        for index, role in enumerate(["partner", "partner", "customer"]):
            partner = Partner.objects.create(name=str(index))
            project.organizations.get_or_create(partner=partner, role=role)
            project.organizations.get_or_create(partner=partner, role=role)
        self.assertEqual(project.organizations.count(), 3)
        self.assertEqual(project.partner.name, "0")

    def test_project_preview_and_internship_filter(self):
        from django.urls import reverse

        project = Project.objects.create(title="Практика", is_published=True, support_kinds=["internships"])
        user = User.objects.create_user(email="review@example.test", role="admin")
        self.client.force_login(user)
        url = reverse("admin:showcase_project_change", args=[project.pk])
        preview = self.client.get(url)
        from django.utils.html import strip_tags

        self.assertIn("Курсы студентов — Локация", " ".join(strip_tags(preview.content.decode()).split()))
        self.assertContains(preview, 'aria-label="Редактировать"')
        self.assertContains(preview, '>edit</span>')
        self.assertNotContains(preview, '>Редактировать</a>')
        self.assertContains(preview, f'href="{url}?edit=1"')
        self.assertNotContains(preview, 'name="title"')
        self.assertNotContains(preview, "Согласованный план")
        self.assertNotContains(preview, 'name="_save"')
        edit = self.client.get(url, {"edit": "1"})
        self.assertNotContains(edit, 'aria-label="Редактировать"')
        toolbar = edit.content.decode().split('id="submit-row"', 1)[1]
        self.assertRegex(toolbar, rf'href="{url}"[^>]*>\s*Отмена\s*</a>')
        self.assertNotContains(preview, "Отмена")
        self.assertContains(edit, 'name="title"')
        self.assertContains(edit, 'name="support_kinds"', count=8)
        self.assertNotContains(edit, 'name="internship"')
        self.assertContains(edit, 'name="is_active"')
        for enabled in (True, False):
            project.is_active = enabled
            project.support_kinds = ["internships"] if enabled else []
            project.save()
            fields = self.client.get(url).context["adminform"]
            values = {field.field["name"]: field.contents() for section in fields
                      for line in section for field in line if field.is_readonly}
            self.assertEqual(values["specialties"], "—")
            self.assertEqual(values["courses"], "—")
            self.assertEqual(values["availability_display"], "Да" if enabled else "Нет")
            self.assertEqual(values["internship_display"], "Есть" if enabled else "Нет")
        project.is_active = True
        project.support_kinds = ["internships"]
        project.save()
        self.client.logout()
        listing = "/api/v1/showcase/projects/?internship=true"
        self.assertTrue(self.client.get(listing).json()["data"][0]["internship"])
        project.support_kinds = ["software"]
        project.save(update_fields=["support_kinds"])
        self.assertEqual(self.client.get(listing).json()["data"], [])

    def test_student_application_api_isolated_from_intake(self):
        from .models import ProjectApplication
        from audit.models import AuditEntry

        url = "/api/v1/showcase/applications/"
        student = User.objects.create_user(email="student@example.test")
        self.client.force_authenticate(student)
        response = self.client.post(url, {"title": "Заявка студента", "first_name": "Иванов Иван"}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(response.data["applicant"], student.pk)
        self.assertNotIn("session_key", response.data)
        legacy = ProjectApplication.objects.get(pk=response.data["id"])
        draft = ProjectApplication.objects.create(session_key="private", applicant=student)
        self.assertFalse(AuditEntry.objects.filter(
            content_type__model="projectapplication", object_id=str(draft.pk)
        ).exists())
        self.assertEqual(self.client.get(f"{url}{draft.pk}/").status_code, 404)
        self.client.force_authenticate(User.objects.create_user(email="admin@example.test", role="admin"))
        for state in ("draft", "submitted_by_author"):
            draft.intake_status = state
            draft.save(update_fields=["intake_status"])
            self.assertEqual(self.client.get(f"{url}{draft.pk}/").status_code, 404)
            self.assertEqual(self.client.post(f"{url}{draft.pk}/approve/").status_code, 404)
        self.assertFalse(Project.objects.exists())
        response = self.client.post(f"{url}{legacy.pk}/approve/")
        self.assertEqual(response.status_code, 200, response.content)
        legacy.refresh_from_db()
        self.assertEqual(legacy.project_id, response.data["project_id"])
        published = Project.objects.published().get()
        self.assertEqual(published.title, legacy.title)
        self.assertEqual(published.applicant, student)
        self.assertNotIn("applicant", response.data)

    def test_internship_column(self):
        from django.urls import reverse

        self.client.force_login(User.objects.create_user(email="admin@example.test", role="admin"))
        for enabled in (True, False):
            Project.objects.create(title=str(enabled), is_published=True, internship=enabled)
        page = self.client.get(reverse("admin:showcase_project_changelist"))
        self.assertContains(page, "field-internship_display", count=2)
        for label in ("Есть", "Нет"):
            self.assertRegex(page.content.decode(), rf'field-internship_display[^>]*>\s*{label}\s*</td>')
