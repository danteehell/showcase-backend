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


class EmployeeAdminTests(TestCase):
    def test_employee_directory(self):
        self.client.force_login(User.objects.create_user(email="admin@example.test", role=User.Roles.ADMIN))
        url = reverse("admin:users_employeeproxy_changelist")
        dashboard = self.client.get(reverse("admin:index")).content.decode()
        self.assertLess(dashboard.index(reverse("admin:users_studentproxy_changelist")), dashboard.index(url))
        self.assertLess(dashboard.index(url), dashboard.index(reverse("admin:users_curatorproxy_changelist")))
        empty = self.client.get(url)
        for label in ("Ничего не найдено", "Сбросить фильтры", "Поиск по разделам", "Введите запрос"):
            self.assertContains(empty, label)
        password = "Example-password-51"
        response = self.client.post(reverse("admin:users_employeeproxy_add"), {
            "email": "employee@example.test", "first_name": "Ирина", "last_name": "Орлова",
            "password1": password, "password2": password, "_save": "1",
        })
        self.assertEqual(response.status_code, 302)
        employee = User.objects.get(email="employee@example.test")
        self.assertEqual(employee.role, User.Roles.EMPLOYEE)
        self.assertFalse(employee.is_staff)
        self.assertEqual(list(self.client.get(url).context["cl"].result_list), [employee])
        page = self.client.get(reverse("admin:users_employeeproxy_change", args=[employee.pk]))
        self.assertContains(page, "Орлова")
        self.assertNotContains(page, "Кафедра")
