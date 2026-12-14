from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless

from django.db import connection, connections
from django.test import Client, TransactionTestCase

from applications.models import Application
from projects.models import Project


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
        self.assertEqual(ids, [Application.objects.get().pk] * 2)
        self.assertEqual(save(None), ids[0])
        self.assertEqual(Project.objects.count(), 1)
        self.client.post(f"/api/draft/{ids[0]}/cancel/")
        self.assertFalse(Project.objects.exists())
