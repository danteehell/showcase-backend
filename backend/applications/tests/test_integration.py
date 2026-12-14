from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless

from django.db import connection, connections
from django.test import Client, TransactionTestCase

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
        self.assertEqual(self.client.get(url).json()["application"], guest)
        self.assertEqual(user.project_applications.count(), 2)
        self.client.logout()
        self.assertIsNone(self.client.get(url).json()["application"])
        self.assertEqual(self.client.post(f"{url}choose/{guest['id']}/").status_code, 403)
