from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless

from django.db import connection, connections
from django.test import Client, TransactionTestCase
from django.urls import reverse

from showcase.models import ProjectApplication
from showcase.models import Project


class AutosaveTests(TransactionTestCase):
    @skipUnless(connection.vendor == "postgresql", "Concurrent writes require PostgreSQL")
    def test_first_save(self):
        self.client.get("/api/draft/")

        def save(_):
            client = Client()
            client.cookies = self.client.cookies.copy()
            try:
                response = client.post("/api/draft/details/", {"details": {}}, content_type="application/json")
                return response.json()["application"]["id"]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            ids = list(pool.map(save, range(2)))
        self.assertEqual(ids, [ProjectApplication.objects.get().pk] * 2)
        self.assertEqual(save(None), ids[0])
        self.assertEqual(Project.objects.count(), 0)
        self.client.post(f"/api/draft/{ids[0]}/cancel/")
        self.assertFalse(Project.objects.exists())

    def test_admin_login_redirect(self):
        from users.models import User

        user = User.objects.create_user(email="staff@example.test", password="test-password", role=User.Roles.ADMIN)
        index = reverse("admin:index")
        login = reverse("admin:login") + "?next=" + index
        self.assertContains(self.client.get(reverse("application_page")), f'href="{login}"')
        response = self.client.post(login, {"username": user.email, "password": "test-password"})
        self.assertRedirects(response, index)

    def test_ownership(self):
        from users.models import User

        user = User.objects.create_user(email="author@example.test", first_name="Alex")
        other = Client()
        other.force_login(user)
        url = "/api/draft/"
        self.assertEqual(other.get(url).json()["initial"]["applicant"]["name"], "Alex")
        other.post(url + "details/", {"details": {}}, content_type="application/json")
        payload = {"details": {"applicant": {"email": user.email, "name": "Guest"}}}
        guest = self.client.post(url + "details/", payload, content_type="application/json").json()["application"]
        self.assertIsNone(ProjectApplication.objects.get(pk=guest["id"]).applicant)
        old = self.client.session.session_key
        self.client.force_login(user)
        self.assertNotEqual(old, self.client.session.session_key)
        self.assertContains(self.client.get("/"), "Выберите черновик")
        self.client.post(f"{url}choose/{guest['id']}/")
        guest["details"]["applicant"]["name"] = "Alex"
        self.assertEqual(self.client.get(url).json()["application"], guest)
        page = self.client.get("/")
        self.assertContains(page, 'name="applicant-name"')
        self.assertTrue(page.context["applicant_form"]["name"].field.widget.attrs["readonly"])
        payload["application_id"] = guest["id"]
        payload["details"]["applicant"]["email"] = "new@example.test"
        saved = self.client.post(url + "details/", payload, content_type="application/json").json()
        self.assertEqual(saved["application"]["details"]["applicant"], {"name": "Alex", "email": "new@example.test"})
        self.assertEqual(user.project_applications.count(), 2)
        self.client.logout()
        self.assertIsNone(self.client.get(url).json()["application"])
        self.assertEqual(self.client.post(f"{url}choose/{guest['id']}/").status_code, 403)
