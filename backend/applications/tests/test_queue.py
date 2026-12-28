from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from users.models import User
from showcase.models import Project, ProjectApplication
from applications.models import Approval, ApplicationVersion, ApprovalDecision


class QueueTests(TestCase):
    def setUp(self):
        self.cpd, self.head, self.other, self.rector, self.curator = [
            User.objects.create_user(email=f"{i}@example.test", role=role)
            for i, role in enumerate(["admin", "direction_head", "direction_head", "rector", "curator"])
        ]
        app = ProjectApplication.objects.create(session_key="test", title="Контрольная тема", intake_status="submitted_by_author")
        self.case = Approval.objects.create(application=app, stage="department", head=self.head, number=1)
        self.version = ApplicationVersion.objects.create(
            approval=self.case, source=app, number=1, fields=app.fields, details={},
            selected_profile_ids=[], submitted_at=timezone.now(),
        )
        self.url = reverse("admin:applications_approval_change", args=[self.case.pk])
        self.queue = reverse("admin:applications_approval_changelist")

    def test_partner_delete_links_to_protected_records(self):
        from users.models import Partner
        from showcase.models import ProjectPartner

        self.client.force_login(self.cpd)
        partner = Partner.objects.create(name="Компания")
        project = Project.objects.create(title="Пример", is_published=True)
        ProjectPartner.objects.create(project=project, partner=partner, role="customer")
        self.version.organizations.create(actor=self.cpd, position=0, alias="Название из формы", partner=partner)
        url = reverse("admin:users_partner_delete", args=[partner.pk])
        page = self.client.get(url)
        self.assertContains(page, self.url + "#version-1")
        self.assertContains(page, "Контрольная тема")
        self.assertContains(page, "Название из формы")
        self.assertContains(page, "Заказчик")
        self.assertContains(page, reverse("admin:showcase_project_change", args=[project.pk]) + "?edit=1#organizations-group")
        self.assertNotContains(page, "OrganizationMatch object")
        self.assertNotContains(page, "#match-org_0")
        self.case.stage = "cpd"
        self.case.save()
        self.assertContains(self.client.post(url, {"post": "yes"}), "#match-org_0")
        self.assertTrue(Partner.objects.filter(pk=partner.pk).exists())
        free = Partner.objects.create(name="Свободная организация")
        self.assertContains(self.client.get(reverse("admin:users_partner_delete", args=[free.pk])), 'name="post"')

    def test_queue_columns(self):
        self.client.force_login(self.cpd)
        ProjectApplication.objects.update(legacy_number=987)
        page = self.client.get(self.queue, {"o": "0"})
        self.assertContains(page, "Название проекта")
        self.assertContains(page, ">987</a>")
        self.assertContains(page, ">Контрольная тема</a>")
        self.assertNotContains(page, "№987 ·")

    def test_queue_stage_filter(self):
        self.client.force_login(self.cpd)
        page = self.client.get(self.queue)
        self.assertEqual(page.context["cl"].list_filter, ("stage",))
        self.assertContains(page, "Отклонено")
        self.assertNotContains(page, "Отклонена")

    def test_dashboard_inbox(self):
        for user in (self.cpd, self.head, self.rector, self.curator):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                page = self.client.get(reverse("admin:index"))
                sections = page.context["dashboard_sections"]
                if user == self.curator:
                    self.assertNotContains(page, self.queue)
                    continue
                self.assertEqual(sections[0]["title"], "Проектная деятельность")
                self.assertEqual(sections[0]["items"][0]["url"], self.queue)
                self.assertContains(page, "Рассмотрение и согласование заявок на проекты")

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

    def test_snapshot_has_one_project_style_row_per_field(self):
        self.client.force_login(self.head)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertGreater(html.count("<dt "), 10)
        self.assertContains(response, 'class="form-row field-line ', count=html.count("<dt "))
        self.assertEqual(html.count("<dt "), html.count("<dd "))
        self.assertContains(response, "Контрольная тема")

    def open_cpd(self):
        self.case.stage = "cpd"
        self.case.save()
        self.client.force_login(self.cpd)
        return self.client.get(self.url).context["marker"]

    def test_decision_fields_follow_choice(self):
        self.open_cpd()
        for choice, expected in [
            ("", {"head"}), ("approve", {"head"}),
            ("return", {"reason"}), ("reject", {"reason", "confirm"}),
        ]:
            response = self.client.get(self.url, {"decision": choice})
            self.assertContains(response, 'name="applicant"')
            self.assertContains(response, "data-return-submit", count=int(choice == "return"))
            if not choice:
                self.assertContains(response, 'id="plan-decision" hidden')
            for name in ("head", "reason", "confirm"):
                check = self.assertContains if name in expected else self.assertNotContains
                check(response, f'name="{name}"')
        self.assertFalse(self.version.decisions.exists())
        self.assertEqual(self.decision(self.cpd, "approve").status_code, 409)
        self.client.force_login(self.head)
        self.case.stage = "department"
        self.case.save()
        response = self.client.get(self.url, {"decision": "approve"})
        self.assertContains(response, "Согласовать и направить в ректорат")
        self.assertNotContains(response, 'name="reason"')

    def test_inline_plan_and_independent_match(self):
        self.version.details = {"quotas": {"profile:1": 2}}
        self.version.save()
        marker = self.open_cpd()
        page = self.client.get(self.url, {"decision": "approve"})
        html = page.content.decode()
        self.assertContains(page, 'href="?decision=approve#decision"')
        self.assertLess(html.index('name="type"'), html.index('id="decision"'))
        self.assertLess(html.index('name="profile:1"'), html.index('id="decision"'))
        self.assertContains(page, 'name="profile:', count=60)
        self.assertContains(page, 'name="profile:1"', count=1)
        for name in ("type", "theme", "duration"):
            self.assertIn("unfold-admin-autocomplete", page.context["plan"][name].as_widget())
        groups = list(page.context["plan"].quota_groups())
        self.assertTrue(groups)
        self.assertFalse(any(group["expanded"] for group in groups))
        self.assertNotContains(page, "Параметры проекта и квоты")
        self.assertNotContains(page, 'name="specialties"')
        self.assertNotContains(page, "Направления участия")
        response = self.client.post(self.url, {
            "operation": "applicant", "applicant": self.cpd.pk, "marker": marker,
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertNotEqual(response.json()["marker"], marker)
        self.assertEqual(response.json()["marker"], self.client.get(self.url).context["marker"])

    def test_create_contact_before_decision(self):
        self.version.details = {"applicant": {
            "name": "Иванов Иван Иванович", "email": "ivan@example.test",
            "telegram": "@ivan", "max_contact": "https://max.ru/ivan",
        }}
        self.version.save()
        data = {"operation": "applicant", "applicant": "new", "marker": self.open_cpd()}
        html = self.client.get(self.url).content.decode()
        self.assertLess(html.index('id="match-applicant"'), html.index("Информация о проекте"))
        response = self.client.post(self.url, data, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        user = self.version.contacts.get().applicant
        self.assertEqual(response.json()["created"]["id"], user.pk)
        self.assertEqual(user.get_full_name(), "Иванов Иван Иванович")
        self.assertEqual((user.telegram, user.max_contact), ("@ivan", "https://max.ru/ivan"))
        self.assertFalse(user.is_active or user.is_staff or user.has_usable_password())
        self.assertFalse(self.version.decisions.exists())
        self.assertEqual(self.client.post(self.url, data).status_code, 409)
        data["marker"] = response.json()["marker"]
        self.assertContains(self.client.post(self.url, data), "Такая почта уже есть")
        self.assertEqual(self.version.contacts.count(), 1)

    def test_manual_contact(self):
        self.version.details = {"applicant": {"email": self.head.email}}
        self.version.save()
        data = {"operation": "applicant", "applicant": self.cpd.pk, "marker": self.open_cpd()}
        self.assertFalse(self.version.contacts.exists())
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(self.version.contacts.last().applicant, self.cpd)
        data["marker"] = self.open_cpd()
        self.client.post(self.url, {**data, "applicant": self.head.pk})
        match = self.version.contacts.last()
        self.assertEqual((match.actor, match.applicant), (self.cpd, self.head))
        self.assertIsNone(ProjectApplication.objects.get().applicant)

    def test_independent_contact_decisions(self):
        from applications.matching import missing_matches

        self.head.last_name = "Орлов"
        self.head.first_name = "Илья"
        self.head.save()
        self.version.details = {
            "leader": {"mode": "candidate"},
            "partners": [{"company": name, "kind": "partner", "website": "", "contact": "", "phone": ""}
                         for name in ("Север", "Юг")],
        }
        self.version.save()
        self.open_cpd()
        def check_prompts(page, selected):
            for key, _, form in page.context["panels"]:
                if not hasattr(form, "confirmed"):
                    continue
                field = form[key]
                self.assertNotIn("data-placeholder", field.as_widget())
                first = next(iter(field)).data
                self.assertEqual(first["value"], "")
                self.assertFalse(first["attrs"].get("disabled"))
                self.assertEqual(first["selected"], selected)

        check_prompts(self.client.get(self.url), selected=True)
        page = self.client.get(self.url, {"decision": "approve"})
        self.assertContains(page, "Ректорат · " + self.rector.email)
        self.assertContains(page, "Орлов Илья · Руководитель направления · " + self.head.email)
        self.assertNotContains(page, f"{self.cpd.email} · {self.cpd.email}")
        for key, value in [("leader", self.head.pk), ("applicant", self.cpd.pk), ("org_0", "new"), ("org_1", "new")]:
            self.assertTrue(list(missing_matches(self.version)))
            response = self.client.post(self.url, {"operation": key, key: value, "marker": self.open_cpd()})
            self.assertEqual(response.status_code, 302)
        self.assertFalse(list(missing_matches(self.version)))
        self.assertEqual(self.version.contacts.get(target="leader").leader, self.head)
        self.assertEqual(self.version.contacts.get(target="applicant").applicant, self.cpd)
        page = self.client.get(self.url, {"decision": "approve"})
        check_prompts(page, selected=False)
        forms = {key: form for key, _, form in page.context["panels"]}
        self.assertEqual(forms["leader"]["leader"].value(), self.head.pk)
        self.assertEqual(forms["applicant"]["applicant"].value(), self.cpd.pk)
        self.assertTrue(all(forms[k].confirmed for k in ("leader", "applicant", "org_0", "org_1")))

    def test_repeated_submission_keeps_only_unchanged_matches(self):
        from copy import deepcopy
        from applications.matching import confirmed_matches, missing_matches
        from applications.approval import begin_review
        from .test_submission import valid_details
        from users.models import Partner

        details = valid_details()
        details["leader"] = {"mode": "candidate", "name": "Иван", "email": self.head.email}
        details["partners"].append(dict(details["partners"][0], company="Юг"))
        self.version.details = deepcopy(details)
        self.version.save()
        self.version.contacts.create(actor=self.cpd, target="both", applicant=self.other, leader=self.head)
        partner_ids = []
        for index, row in enumerate(details["partners"]):
            partner = Partner.objects.create(name=row["company"])
            partner_ids.append(partner.pk)
            self.version.organizations.create(actor=self.cpd, position=index, alias=partner.name, partner=partner)

        app = self.case.application
        app.details = details
        details["applicant"]["max_contact"] = "test"
        details["partners"].reverse()
        second = begin_review(self.case, app)
        self.assertFalse(list(missing_matches(second)))
        self.assertEqual(confirmed_matches(second)[1], dict(enumerate(reversed(partner_ids))))
        self.assertFalse(second.contacts.exists() or second.organizations.exists())
        self.client.force_login(self.cpd)
        matches = self.client.get(self.url).context["matches"]
        self.assertTrue(all(form.confirmed for form in matches.values()))

        details["applicant"]["email"] = "different@example.test"
        details["partners"][0]["company"] = "Другая"
        third = begin_review(self.case, app)
        self.assertEqual([err.params["target"] for err in missing_matches(third)], ["applicant", "org_0"])
        app.details = self.version.details
        fourth = begin_review(self.case, app)
        self.assertEqual([err.params["target"] for err in missing_matches(fourth)], ["applicant", "org_1"])

    def test_partner_representative(self):
        from users.models import Partner
        from applications.matching import OrganizationForm

        self.version.details = {"partners": [dict(company="Кампус", website="", kind="partner",
                                                  contact="Кузнецов Иван Игоревич", phone="123")]}
        self.version.save()
        for create in (True, False):
            partners = list(Partner.objects.all())
            value = "new" if create else Partner.objects.get(name="Кампус").pk
            form = OrganizationForm(self.version, {"org_0": value}, index=0, partners=partners,
                                    aliases=set(), initial=None)
            self.assertTrue(form.is_valid(), form.errors)
            form.save(self.cpd)
        user = Partner.objects.get(name="Кампус").representatives.get().user
        self.assertEqual((user.last_name, user.first_name, user.middle_name), ("Кузнецов", "Иван", "Игоревич"))
        self.assertEqual(user.role, User.Roles.PARTNER)
        self.assertIsNone(user.email)
        self.assertEqual(user.phone, "123")
        self.client.force_login(self.cpd)
        company = Partner.objects.get(name="Кампус")
        page = self.client.get(reverse("admin:users_partner_change", args=[company.pk]))
        contact_url = reverse("admin:users_partnerproxy_change", args=[user.pk])
        self.assertContains(page, f'href="{contact_url}"')
        self.assertNotContains(page, 'name="phone"')
        contact = self.client.get(contact_url)
        self.assertContains(contact, 'name="phone"')
        self.assertNotContains(contact, 'name="email"')
        self.assertNotContains(self.client.get(reverse("admin:users_user_change", args=[user.pk])), 'name="email"')
        self.assertFalse(user.is_active or user.has_usable_password())

    def test_organizations(self):
        from users.models import Partner

        partner = Partner.objects.create(name="Сбербанк")
        self.version.details = {"partners": [
            {"kind": role, "company": name, "website": "https://example.test", "contact": "A", "phone": "1"}
            for role, name in [("partner", "Сбер"), ("customer", "Сбербанк")]
        ]}
        self.version.save()
        data = {"operation": "org_0", "marker": self.open_cpd(), "org_0": partner.pk, "org_1": partner.pk}
        page = self.client.get(self.url)
        self.assertContains(page, '<option value="" selected>Выберите организацию</option>', html=True, count=2)
        response = self.client.post(self.url, {**data, "org_0": ""}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.version.organizations.exists())
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(self.client.post(self.url, data).status_code, 409)
        self.assertEqual(list(self.version.organizations.values_list("position", flat=True)), [0])
        self.assertEqual(self.client.post(self.url, {
            "operation": "org_1", "marker": self.open_cpd(), "org_1": partner.pk,
        }).status_code, 302)
        page = self.client.get(self.url)
        self.assertContains(page, 'data-value class="break-words">Сбербанк</span>', count=2)
        self.assertNotContains(page, "Сбербанк · №")
        self.assertNotContains(page, "Возможное совпадение · Сбербанк")
        self.assertEqual(set(self.version.organizations.values_list("alias", flat=True)), {"Сбер", "Сбербанк"})
        self.assertEqual({self.version.details["partners"][m.position]["kind"] for m in self.version.organizations.all()},
                         {"partner", "customer"})

    def test_unlink_inherited_matches_after_reordering(self):
        from applications.approval import begin_review
        from applications.matching import confirmed_matches
        from users.models import Partner

        app = self.case.application
        app.applicant = self.other
        app.save()
        rows = [{"company": name, "website": "", "kind": "partner"} for name in ("Север", "Юг")]
        self.version.details = {"partners": rows}
        self.version.save()
        for index, row in enumerate(rows):
            partner = Partner.objects.create(name=row["company"])
            self.version.organizations.create(position=index, actor=self.cpd, alias=partner.name, partner=partner)
        app.details = {"partners": rows[::-1]}
        version = begin_review(self.case, app)
        for key in ("org_0", "applicant"):
            response = self.client.post(self.url, {"operation": key, key: "", "marker": self.open_cpd()})
            self.assertEqual(response.status_code, 302)
        self.assertEqual(confirmed_matches(version), ({}, {1: Partner.objects.get(name="Север").pk}))
        self.assertEqual(self.version.organizations.get(position=1).detached_name, "Юг")
        next_version = begin_review(self.case, app)
        self.assertEqual(next_version.approval.application.applicant_id, self.other.pk)
        self.assertEqual(confirmed_matches(next_version)[0], {})

    def test_unlink_only_at_cpd(self):
        from applications.matching import confirmed_matches, missing_matches
        from users.models import Partner
        from .test_submission import valid_details

        self.version.details = valid_details()
        self.version.details["leader"] = {"mode": "candidate"}
        self.version.save()
        partner = Partner.objects.create(name="Компания")
        self.version.organizations.create(actor=self.cpd, partner=partner, position=0, alias=partner.name)
        self.version.contacts.create(actor=self.cpd, target="both", applicant=self.other, leader=self.head)
        self.client.force_login(self.head)
        marker = self.client.get(self.url).context["marker"]
        data = {"operation": "org_0", "org_0": "", "marker": marker}
        self.assertEqual(self.client.post(self.url, data).status_code, 409)
        self.assertEqual(confirmed_matches(self.version)[1], {0: partner.pk})
        marker = self.open_cpd()
        for key in ("org_0", "applicant", "leader"):
            response = self.client.post(self.url, {"operation": key, key: "", "marker": marker},
                                        HTTP_X_REQUESTED_WITH="XMLHttpRequest")
            self.assertEqual(response.status_code, 200, response.content)
            marker = response.json()["marker"]
            if key == "applicant":
                self.assertEqual(confirmed_matches(self.version)[0], {"leader": self.head.pk})
        self.assertEqual(confirmed_matches(self.version), ({}, {}))
        self.assertEqual(len(list(missing_matches(self.version))), 3)
        self.assertFalse(partner.organizationmatch_set.exists())
        self.assertTrue(User.objects.filter(pk=self.other.pk).exists())
        partner.delete()

    def test_plan(self):
        from .catalog_data import create_project_choices

        create_project_choices()
        from users.models import Specialty, EducationalProgram
        from .test_submission import valid_details

        self.version.details = valid_details()
        self.version.save()
        marker = self.open_cpd()
        self.client.post(self.url, {"operation": "applicant", "applicant": self.cpd.pk, "marker": marker})
        direction = Specialty.objects.first()
        data = {"marker": self.open_cpd(), "operation": "plan", "type": "initiative", "theme": "it",
                "duration": "one_semester", "head": self.other.pk,
                "seats": 5, "any": 3, "profile:1": 1}
        self.assertContains(self.client.post(self.url, data), "Сумма квот")
        data["any"] = 2
        data["specialty:ФИТ:09.03.01"] = 2
        blocked = self.client.post(self.url, data)
        self.assertContains(blocked, 'role="alert" class="text-red-600')
        self.assertContains(blocked, "Привяжите организацию", count=1)
        self.assertContains(blocked, 'data-match-error="org_0"', count=1)
        self.assertContains(blocked, 'href="#match-org_0"')
        self.assertContains(blocked, 'id="match-org_0"')
        self.assertNotContains(blocked, 'href="#match-applicant"')
        self.assertNotContains(blocked, "Проверьте параметры проекта")
        self.client.post(self.url, {"operation": "org_0", "marker": self.open_cpd(), "org_0": "new"})
        data["marker"] = self.open_cpd()
        direction.head = self.head
        direction.save()
        for invalid in (self.curator, self.rector, self.cpd):
            self.assertContains(self.client.post(self.url, {**data, "head": invalid.pk}), "действующего руководителя")
        self.assertNotContains(self.client.post(self.url, {**data, "preview": 1}), "№1 — 1")
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.case.refresh_from_db()
        self.assertEqual((self.case.stage, self.case.head), ("department", self.other))
        self.assertEqual(self.case.number, 2)
        approved = self.case.versions.get(number=2)
        self.assertEqual(approved.author_version, self.version)
        self.assertEqual(approved.details["team"]["seats"], 5)
        self.assertEqual(approved.details["quotas"]["any"], 2)
        self.assertFalse(self.version.decisions.exists())
        self.assertEqual(approved.decisions.get().actor, self.cpd)
        self.assertEqual(self.client.post(self.url, data).status_code, 403)
        self.assertEqual(self.case.versions.count(), 2)
        page = self.client.get(self.url)
        self.assertNotContains(page, "Согласованный план")
        self.assertNotContains(page, "Руководитель направления ·")
        self.assertContains(page, "Правки ЦПД")
        self.assertContains(page, "Исходная заявка")
        self.assertContains(page, "История версии", count=2)
        self.assertEqual(sum(self.case.agreed["profile_seats"].values()), 5)
        expected = set(EducationalProgram.objects.filter(
            pk__in=list(self.case.agreed["profile_seats"])
        ).values_list("specialty_id", flat=True))
        self.assertEqual(self.case.agreed["specialties"], sorted(expected))
        self.assertEqual(set(self.case.application.specialties.values_list("pk", flat=True)), expected)
        self.version.details["profile_seats"] = {"1": 1}
        self.version.save(update_fields=["details"])
        page = self.client.get(self.url)
        for hidden in ("Распределение по профилям", "profile_seats", "№1 — 1", "Пересчитать места"):
            self.assertNotContains(page, hidden)
        self.assertContains(page, "Проектная команда")
        self.version.refresh_from_db()
        self.assertEqual(self.version.details["quotas"]["any"], "10")
        self.client.force_login(self.head)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.decision(self.other, "approve").status_code, 302)

        self.assertEqual(approved.decisions.count(), 2)
        self.assertFalse(Project.objects.exists())
        self.assertEqual(self.decision(self.rector, "approve").status_code, 302)
        project = self.case.application.project
        self.assertEqual(set(project.specialties.values_list("pk", flat=True)), expected)
        self.assertEqual(project.type, self.case.application.type)
        self.assertEqual(project.organizations.get().role, "partner")
        self.assertTrue(project.internship)
        self.assertIsNone(project.curator)

    def test_versions_follow_content_not_routing(self):
        from .catalog_data import create_project_choices

        create_project_choices()
        from .test_submission import valid_details
        from applications.approval import start_revision

        self.version.details = valid_details()
        self.version.details["quotas"] = {"profile:1": "25"}
        self.version.save()
        self.case.author_email = "author@example.test"
        self.case.save()
        self.client.post(self.url, {"operation": "applicant", "applicant": self.cpd.pk, "marker": self.open_cpd()})
        self.client.post(self.url, {"operation": "org_0", "org_0": "new", "marker": self.open_cpd()})
        data = {"operation": "plan", "type": "initiative", "theme": "it", "duration": "one_semester",
                "seats": 25, "profile:1": 25, "head": self.other.pk}

        def approve(number):
            self.client.force_login(self.cpd)
            data["marker"] = self.client.get(self.url).context["marker"]
            self.assertEqual(self.client.post(self.url, data).status_code, 302)
            self.case.refresh_from_db()
            self.assertEqual(self.case.number, number)

        approve(1)
        self.decision(self.other, "return", reason="Срок")
        self.client.force_login(self.cpd)
        returned = self.client.get(self.url)
        self.assertNotContains(returned, "data-plan-field")
        for field in ("type", "theme", "duration", "seats", "any"):
            self.assertContains(returned, f'name="{field}"', count=1)
        self.assertContains(returned, 'name="profile:1"', count=1)
        data.update(duration="academic_year", theme="design")
        approve(2)
        self.assertEqual(self.version.decisions.count(), 2)
        self.decision(self.other, "return", reason="Назначение")
        data.update(head=self.head.pk)
        approve(2)
        page = self.client.get(self.url)
        self.assertContains(page, f"Направлено на согласование — {self.other.email}", count=2)
        self.assertContains(page, f"Направлено на согласование — {self.head.email}", count=1)
        self.decision(self.head, "return", reason="Бюджет")
        self.decision(self.cpd, "return", reason="Уточнить")
        draft = start_revision(self.case.pk, expected_version=2)
        self.assertEqual(draft.details["project"]["duration"], "academic_year")
        self.assertEqual(draft.details["project"]["theme"], "design")
        self.assertEqual(self.case.versions.get(number=2).decisions.count(), 5)
        self.assertEqual(self.case.versions.count(), 2)

    def decision(self, user, action, **kwargs):
        self.client.force_login(user)
        marker = self.client.get(self.url).context["marker"]
        response = self.client.post(self.url, {"marker": marker, "operation": "decision",
                                               "action": action, **kwargs})
        self.case.refresh_from_db()
        return response

    def test_head(self):
        self.assertEqual(self.decision(self.head, "approve").status_code, 302)
        self.assertEqual(self.case.stage, "rectorate")
        self.assertEqual(self.client.post(self.url, {"marker": "department-1-0-0-0"}).status_code, 403)

    def test_head_return(self):
        self.assertContains(self.decision(self.head, "return"), "Укажите причину")
        self.decision(self.head, "return", reason="Уточнить")
        self.assertEqual(self.case.stage, "cpd")

    def test_head_reject(self):
        self.assertContains(self.decision(self.head, "reject", reason="Причина"), "Подтвердите отказ")
        self.decision(self.head, "reject", reason="Причина", confirm="on")
        self.assertEqual(self.case.stage, "rejected")

    def test_rector(self):
        app = self.case.application
        app.first_name = "Кузнецов Алексей Алексеевич"
        app.tasks = "Подготовить прототип"
        app.preliminary_budget = 1200
        app.save()
        self.version.details = {"leader": {"mode": "candidate"}}
        self.version.save()
        self.version.contacts.create(actor=self.cpd, target="applicant", applicant=self.cpd)
        self.version.contacts.create(actor=self.cpd, target="leader", leader=self.curator)
        self.decision(self.head, "approve")
        self.assertEqual(self.decision(self.rector, "approve").status_code, 302)
        self.assertEqual(self.case.stage, "approved")
        decision = self.version.decisions.last()
        self.assertEqual(decision.actor, self.rector)
        self.assertTrue(decision.created_at)
        self.case.application.refresh_from_db()
        self.assertEqual(self.case.application.status, "approved")
        project = self.case.application.project
        self.assertEqual(project.curator, self.curator)
        self.assertEqual(project.title, app.title)
        self.assertEqual(project.applicant, self.cpd)
        self.assertEqual(project.list_items.get().text, app.tasks)
        self.assertEqual(project.preliminary_budget, 1200)
        self.assertFalse(project.is_active or project.is_published or project.spots_remaining)
        self.assertFalse(Project.objects.published().exists())
        self.assertEqual(self.client.post(self.url, {"operation": "decision", "action": "approve"}).status_code, 403)
        self.assertEqual(Project.objects.count(), 1)
        self.client.force_login(self.cpd)
        self.assertContains(self.client.get(self.url), f"Открыть проект №{project.pk}")
        self.assertContains(self.client.get(reverse("admin:showcase_project_changelist")), app.title)
        self.assertEqual(self.client.get(reverse("admin:showcase_project_change", args=[project.pk])).status_code, 200)

    def test_rector_return_and_stale_post(self):
        self.decision(self.head, "approve")
        self.decision(self.rector, "return", reason="Уточнить")
        self.assertEqual((self.case.stage, self.case.head), ("department", self.head))
        self.client.force_login(self.head)
        stale = {"operation": "decision", "action": "approve", "marker": "department-1-0-0-0"}
        self.assertEqual(self.client.post(self.url, stale).status_code, 409)
        self.decision(self.head, "approve")
        self.decision(self.rector, "reject", reason="Причина", confirm="on")
        self.assertFalse(Project.objects.exists())
        self.assertEqual(self.case.stage, "rejected")
        self.assertEqual(self.version.decisions.count(), 4)
