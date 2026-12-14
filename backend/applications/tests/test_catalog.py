from importlib import import_module

from django.db import connection
from django.test import TestCase

from applications.profile_catalog import profiles, specialty_map, profile_prompt
from users.models import Faculty, LegacyQuota, Specialty, StudyProfile


class CatalogTests(TestCase):
    def test_all_faculties(self):
        mapping = specialty_map()
        self.assertEqual(len(mapping), 60)
        for row in profiles():
            self.assertEqual(mapping[row.pk].code, row.specialty.code)
        self.assertEqual(len(set(mapping.values())), 35)
        self.assertGreater(len({(p.specialty.code, p.faculty_id) for p in profiles()}), 35)

    def test_reseed_preserves_live_catalog(self):
        profile = profiles().get(pk=1)
        Faculty.objects.filter(pk=profile.faculty_id).update(name="Новое название факультета")
        StudyProfile.objects.filter(pk=1).update(name="Новый профиль")
        models = (Faculty, Specialty, StudyProfile, LegacyQuota)
        counts = [model.objects.count() for model in models]
        migration = import_module("users.migrations.0015_seed_profile_catalog").Migration
        with connection.cursor() as cursor:
            for statement in connection.ops.prepare_sql_script(migration.operations[0].sql):
                cursor.execute(statement)
        self.assertEqual([model.objects.count() for model in models], counts)
        faculty = self.client.get("/api/profiles/").json()["faculties"][0]
        self.assertEqual(faculty["name"], "Новое название факультета")
        self.assertEqual(faculty["profiles"][0]["name"], "Новый профиль")
        self.assertIn("## 1 Новый профиль", profile_prompt())
