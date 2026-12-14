from django.test import TestCase

from applications.profile_catalog import PROFILES, specialty_map


class CatalogTests(TestCase):
    def test_all_faculties(self):
        mapping = specialty_map()
        self.assertEqual(len(mapping), 60)
        for row in PROFILES:
            self.assertEqual(mapping[row["id"]].code, row["code"])
        self.assertEqual(len(set(mapping.values())), 35)
        self.assertGreater(len({(p["code"], p["faculty"]) for p in PROFILES}), 35)
