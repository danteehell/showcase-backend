from django.test import TestCase
from django.urls import reverse

from .models import User


class RectorAdminTests(TestCase):
    def test_rectorate_list(self):
        admin = User.objects.create_user(email="admin@example.test", role=User.Roles.ADMIN)
        rector = User.objects.create_user(email="rector@example.test", role=User.Roles.RECTOR)
        url = reverse("admin:users_rectorproxy_changelist")
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("admin:index")), url)
        response = self.client.get(url)
        self.assertContains(response, "Ректорат")
        self.assertEqual([item.pk for item in response.context["cl"].result_list], [rector.pk])
        self.client.force_login(rector)
        self.assertEqual(self.client.get(url).status_code, 403)
