from importlib import import_module

from django.db import connection
from django.test import TestCase

from applications.profile_catalog import profiles, specialty_map, profile_prompt
from users.models import Faculty, LegacyQuota, Specialty, EducationalProgram


class CatalogTests(TestCase):
    def test_faculty_rename_keeps_quotas(self):
        from django.urls import reverse
        from applications.profile_catalog import specialty_profiles
        from users.models import User

        self.client.force_login(User.objects.create_user(email="admin@example.test", role="admin"))
        faculty = profiles().first().faculty
        keys = specialty_profiles()
        url = reverse("admin:users_faculty_change", args=[faculty.pk])
        form = self.client.get(url).context["adminform"].form
        self.assertEqual(list(form.fields), ["name", "abbreviation", "dean"])
        for label in ("ФГИК", "ФГиИК"):
            response = self.client.post(url, {"name": faculty.name, "abbreviation": label, "_save": "1"})
            self.assertEqual(response.status_code, 302)
            faculty.refresh_from_db()
            self.assertEqual(faculty.abbreviation, label)
            self.assertEqual(specialty_profiles(), keys)

    def test_program_admin(self):
        from django.urls import reverse
        from users.models import User

        self.client.force_login(User.objects.create_user(email="admin@example.test", role="admin"))
        first = profiles().first()
        page = self.client.get(reverse("admin:users_educationalprogram_changelist"))
        self.assertContains(page, "Образовательные программы")
        self.assertNotContains(page, "Номер профиля")
        self.assertNotIn("id", page.context["cl"].list_display)
        self.assertContains(page, f"{first.specialty.code} {first.specialty.name}")
        url = reverse("admin:users_educationalprogram_add")
        self.assertNotContains(self.client.get(url), 'name="id"')
        response = self.client.post(url, {
            "faculty": first.faculty_id, "specialty": first.specialty_id,
            "name": "Новая программа", "description": "Описание программы", "_save": "1",
        })
        self.assertEqual(response.status_code, 302)
        program = EducationalProgram.objects.get(name="Новая программа")
        self.assertGreater(program.pk, 60)
        self.assertEqual(program.description, "Описание программы")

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
        EducationalProgram.objects.filter(pk=1).update(name="Новый профиль")
        models = (Faculty, Specialty, EducationalProgram, LegacyQuota)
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
