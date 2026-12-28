from unittest.mock import patch
from uuid import uuid4

from django.test import Client, TestCase

from showcase.models import ProjectApplication
from applications.profile_catalog import profile_ids, specialty_profiles

from .test_draft import editor_payload, editor_reply, model_reply, valid_fields


def valid_details():
    return {
        "applicant": {
            "regulation": True, "consent": True, "name": "Тестовый заявитель",
            "workplace": "Политех", "phone": "+7 999 123-45-67", "email": "author@example.com",
        },
        "project": {"type": "initiative", "theme": "it", "duration": "semester", "budget": "0"},
        "partners": [{
            "company": "Тестовый партнёр", "kind": "partner", "website": "example.com",
            "contact": "Тестовый контакт", "phone": "+7 999 123-45-68",
        }],
        "leader": {"mode": "self"},
        "support": {"kinds": ["classes", "consultations", "equipment", "samples", "materials", "software", "site", "internships"]},
        "team": {"seats": "25"},
        "quotas": {"any": "10", "892": "5", "893": "10"},
    }


class SubmissionTests(TestCase):
    def test_public_status_and_link_request_are_removed(self):
        for url in ("/application/access/", "/application/status/1/"):
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, {"number": 1, "email": "author@example.test"}).status_code, 404)
        self.assertNotContains(self.client.get("/"), "/application/status/")


    def setUp(self):
        from .catalog_data import create_project_choices

        create_project_choices()
        self.fields = valid_fields()
        for module in ("reviews", "profile_matching"):
            self.enterContext(patch(f"applications.{module}.required_setting", return_value="test-model"))
            self.enterContext(patch(f"applications.{module}.provider_name", return_value="test-provider"))
        review_factory = self.enterContext(patch("applications.reviews.get_chat_client"))
        self.review_complete = review_factory.return_value.complete
        self.review_complete.return_value = editor_reply()
        match_factory = self.enterContext(patch("applications.profile_matching.get_chat_client"))
        self.match_complete = match_factory.return_value.complete
        self.match_complete.return_value = model_reply('{"profile_ids": [3, 1]}')

    def post(self, path, values, browser=None, key=None):
        return (browser or self.client).post(
            f"/api/{path}/", values, content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),
        )

    def review(self, fields):
        response = self.post("review", editor_payload(self.client, fields))
        self.assertEqual(response.status_code, 200, response.content)
        return response

    def match(self, fields=None, **kwargs):
        return self.post("profile-matcher", self.fields if fields is None else fields, **kwargs)

    def payload(self, match, fields=None, ids=None):
        return {
            "application_id": ProjectApplication.objects.get().pk,
            "match_id": match.json()["id"],
            "fields": self.fields if fields is None else fields,
            "selected_profile_ids": [60, 3] if ids is None else ids,
            "details": valid_details(),
        }

    def test_imported_allocation_key(self):
        from applications.seat_allocation import allocation_state

        self.client.get("/api/draft/")
        ProjectApplication.objects.create(pk=999, session_key=self.client.session.session_key, original_allocation_id=1)
        quotas = {"any": "11"}
        response = self.post("draft/details", {"details": {"quotas": quotas}}).json()
        self.assertNotIn("allocation", response)
        application = ProjectApplication.objects.get()
        self.assertEqual(application.allocation_key, 1)
        self.assertEqual(allocation_state(application.allocation_key, quotas), allocation_state(1, quotas))

    def test_submission_requires_whole_rubles(self):
        self.review(self.fields)
        payload = self.payload(self.match())
        payload["details"]["project"]["budget"] = "120.50"
        response = self.post("submit", payload)
        self.assertEqual(response.status_code, 400)
        self.assertIn("project-budget", response.json()["errors"])
        payload["details"]["project"]["budget"] = "120"
        self.assertEqual(self.post("submit", payload).status_code, 200)
        self.assertEqual(ProjectApplication.objects.get().details["project"]["budget"], 120)

    def test_catalog_groups_all_profiles(self):
        faculties = self.client.get("/api/profiles/").json()["faculties"]
        ids = [profile["id"] for faculty in faculties for profile in faculty["profiles"]]
        self.assertEqual(len(faculties), 9)
        self.assertEqual(sorted(ids), list(range(1, 61)))

    def test_match_requires_current_review_and_is_restored(self):
        self.assertEqual(self.match().status_code, 409)
        self.assertFalse(ProjectApplication.objects.exists())
        self.review(self.fields)
        changed = {**self.fields, "title": "Другой проект"}
        self.assertEqual(self.match(changed).status_code, 409)
        self.assertEqual(self.match({}).status_code, 400)
        matched = self.match()
        self.assertEqual(matched.status_code, 200, matched.content)
        self.assertEqual(matched.json()["recommended_profile_ids"], [1, 3])
        self.assertEqual(self.match().json(), matched.json())
        self.assertEqual(self.client.get("/api/draft/").json()["profile_match"], matched.json())
        self.match_complete.assert_called_once()
        response_format = self.match_complete.call_args.kwargs["response_format"]
        self.assertTrue(response_format["json_schema"]["strict"])
        self.assertEqual(response_format["json_schema"]["schema"]["required"], ["profile_ids"])
        self.assertEqual(ProjectApplication.objects.get().llm_calls.filter(stage="editing").count(), 1)

    def test_reads_legacy_match_from_draft(self):
        self.review(self.fields)
        self.assertEqual(self.match().status_code, 200)
        call = ProjectApplication.objects.get().llm_calls.get(stage="profile_matcher")
        call.request.pop("response_format")
        call.response = model_reply("[3,1]").raw_response
        call.save(update_fields=["request", "response"])
        match = self.client.get("/api/draft/").json()["profile_match"]
        self.assertEqual(match["recommended_profile_ids"], [1, 3])

    def test_invalid_match_is_logged_and_retry_can_return_empty_list(self):
        self.review(self.fields)
        self.match_complete.side_effect = [model_reply('{"profile_ids": [61]}'), model_reply('{"profile_ids": []}')]
        failed = self.match()
        self.assertEqual(failed.status_code, 502, failed.content)
        call = ProjectApplication.objects.get().llm_calls.get(stage="profile_matcher")
        self.assertIn("[61]", call.response)
        self.assertIsNone(self.client.get("/api/draft/").json()["profile_match"])
        matched = self.match()
        self.assertEqual(matched.json()["recommended_profile_ids"], [])
        invalid = self.payload(matched, ids=[])
        invalid["details"]["quotas"] = {}
        rejected = self.post("submit", invalid)
        self.assertEqual(rejected.status_code, 400, rejected.content)
        self.assertEqual(ProjectApplication.objects.get().intake_status, ProjectApplication.IntakeStatus.DRAFT)
        sent = self.post("submit", self.payload(matched, ids=[3]))
        self.assertEqual(sent.status_code, 200, sent.content)

    def test_match_and_submit_wait_for_pending_decisions(self):
        self.review_complete.return_value = editor_reply(goal={
            "status": "revision",
            "text": "Создать прототип системы для совместной работы над заявками.",
            "questions": [],
        })
        self.review(self.fields)
        self.assertEqual(self.match().status_code, 409)
        payload = editor_payload(self.client, self.fields)
        draft = {
            "application_id": payload["application_id"],
            "match_id": None,
            "fields": self.fields,
            "selected_profile_ids": [3],
            "details": valid_details(),
        }
        self.assertEqual(self.post("submit", draft).status_code, 409)
        decided = self.post("review/decision", {**payload, "field": "goal", "action": "skipped"})
        self.assertEqual(decided.status_code, 200)
        self.assertEqual(self.match().status_code, 200)

    def test_submission_is_scoped_to_session_and_idempotent(self):
        self.review(self.fields)
        matched = self.match()
        payload = self.payload(matched)
        self.assertEqual(self.post("submit", payload, Client()).status_code, 404)
        self.assertEqual(self.post("submit", {**payload, "selected_profile_ids": [61]}).status_code, 400)
        self.assertEqual(self.post("submit", {**payload, "fields": {**self.fields, "title": "Другой проект"}}).status_code, 409)
        sent = self.post("submit", payload)
        self.assertEqual(sent.status_code, 200, sent.content)
        self.assertEqual(sent.json()["application"]["status"], "submitted_by_author")
        self.assertEqual(sent.json()["application"]["selected_profile_ids"], [3, 60])
        self.assertTrue(sent.json()["application"]["submitted_at"])
        self.assertEqual(self.post("submit", payload).json(), sent.json())
        self.assertEqual(self.post("submit", {**payload, "selected_profile_ids": [1]}).status_code, 409)
        self.assertIsNone(self.client.get("/api/draft/").json()["application"])

    def test_manual_selection_can_be_submitted_after_review_without_matching(self):
        self.review(self.fields)
        application = ProjectApplication.objects.get()
        payload = {
            "application_id": application.pk,
            "match_id": None,
            "fields": {**self.fields, "title": "Изменённый проект"},
            "selected_profile_ids": [3],
            "details": valid_details(),
        }
        self.assertEqual(self.post("submit", payload).status_code, 409)
        payload["fields"] = self.fields
        sent = self.post("submit", payload)
        self.assertEqual(sent.status_code, 200, sent.content)
        self.assertEqual(sent.json()["application"]["selected_profile_ids"], [3])
        self.match_complete.assert_not_called()

    def test_submit_allocates_23_seats_with_exclusions_and_stable_remainder(self):
        self.client.get("/api/draft/")
        ProjectApplication.objects.create(pk=1, session_key=self.client.session.session_key)
        self.review(self.fields)
        specialty = "specialty:ФИТ:09.03.03"
        profile, *others = sorted(specialty_profiles()[specialty])
        outside_profile = min(profile_ids() - set(others) - {profile})
        details = valid_details()
        details["team"]["seats"] = "23"
        details["quotas"] = {"any": "10", specialty: "3", f"profile:{profile}": "10"}
        details["partners"].append({
            "company": "Контрольный заказчик", "kind": "customer", "website": "https://customer.example",
            "contact": "Тестовый контакт", "phone": "+7 000 000-00-00",
        })
        application = ProjectApplication.objects.get()
        saved = self.post("draft/details", {"application_id": application.pk, "details": details}).json()
        for data in (saved, self.client.get("/api/draft/").json()):
            self.assertNotIn("allocation", data)
            self.assertNotIn("profile_seats", data["application"]["details"])
            self.assertEqual(data["application"]["details"]["quotas"], details["quotas"])
        from applications.seat_allocation import allocation_state
        seats = {str(k): v for k, v in allocation_state(application.pk, details["quotas"])["profile_seats"].items()}
        # The source application ID seeds the remainder distribution.
        self.assertEqual(application.pk, 1)
        self.assertEqual(seats, {
            "29": 10, "30": 2, "32": 1, "1": 1, "3": 1, "7": 1, "9": 1,
            "13": 1, "23": 1, "33": 1, "35": 1, "39": 1, "49": 1,
        })
        self.assertEqual(seats[str(profile)], 10)
        self.assertEqual(sorted(seats[str(other)] for other in others), [1, 2])
        self.assertEqual(sum(seats.values()), 23)
        outside = set(map(int, seats)) - specialty_profiles()[specialty]
        self.assertEqual(len(outside), 10)
        self.assertTrue(all(seats[str(key)] == 1 for key in outside))

        payload = {
            "application_id": application.pk, "match_id": None,
            "fields": self.fields, "selected_profile_ids": [outside_profile], "details": details,
        }
        response = self.post("submit", payload)
        self.assertEqual(response.status_code, 200, response.content)
        application.refresh_from_db()
        self.assertNotContains(response, "profile_seats")
        self.assertEqual(application.selected_profile_ids, sorted(map(int, seats)))
        self.assertEqual(application.details["profile_seats"], seats)
        self.assertEqual(application.submitted_version.details["profile_seats"], seats)
        self.assertEqual(response.json()["application_number"], application.pk)
        self.assertEqual(application.submitted_version.approval.stage, "cpd")
        self.assertEqual(
            [(p["company"], p["kind"]) for p in application.submitted_version.details["partners"]],
            [("Тестовый партнёр", "partner"), ("Контрольный заказчик", "customer")],
        )
        self.assertEqual(self.post("submit", payload).json(), response.json())
        version = application.submitted_version
        application.type.name = "Changed"
        application.type.save()
        application.title = "Changed"
        application.save()
        version.refresh_from_db()
        self.assertEqual(version.catalog["type"], "Инициативный")
        self.assertEqual(version.fields, self.fields)
        self.assertEqual(version.approval.versions.count(), 1)

    def test_quota_without_eligible_profiles_is_invalid(self):
        self.review(self.fields)
        application = ProjectApplication.objects.get()
        specialty = "specialty:ИГиИК:54.03.01"
        details = valid_details()
        details["quotas"] = {"profile:1": "10", specialty: "15"}
        saved = self.post("draft/details", {"application_id": application.pk, "details": details}).json()
        self.assertIn(specialty, saved["quota_errors"])
        payload = {
            "application_id": application.pk, "match_id": None,
            "fields": self.fields, "selected_profile_ids": [], "details": details,
        }
        rejected = self.post("submit", payload)
        self.assertEqual(rejected.status_code, 400, rejected.content)
        self.assertIn(f"quota-{specialty}", rejected.json()["errors"])

    def test_seat_plan_is_cached_applied_and_invalidated_by_changed_size(self):
        self.review(self.fields)
        application = ProjectApplication.objects.get()
        details = valid_details()
        details["quotas"] = {"any": "25"}
        self.post("draft/details", {"application_id": application.pk, "details": details})
        self.match_complete.return_value = model_reply(
            '{"profiles":[{"profile_id":1,"seats":12},{"profile_id":3,"seats":10}]}'
        )
        plan = self.match({**self.fields, "seats": 25})
        self.assertEqual(plan.status_code, 200, plan.content)
        plan = plan.json()
        self.assertEqual(plan, self.match({**self.fields, "seats": 25}).json())
        self.assertEqual(plan, self.client.get("/api/draft/").json()["profile_match"])
        self.match_complete.assert_called_once()
        self.assertNotIn("allocation", plan)
        from applications.profile_matching import match_with_plan
        allocation = match_with_plan(application.llm_calls.get(pk=plan["id"]))["allocation"]
        self.assertEqual(sum(row["seats"] for row in allocation), 25)
        reserve = [row for row in allocation if row["reserve_seats"]]
        self.assertEqual(len(reserve), 3)
        self.assertTrue(all(row["profile_id"] not in {1, 3} and row["seats"] == 1 for row in reserve))
        payload = {
            "application_id": application.pk, "match_id": plan["id"], "seats": 25,
            "fields": self.fields, "expected_quotas": details["quotas"],
        }
        self.assertEqual(self.post("profile-matcher/apply", payload).status_code, 409)
        self.assertEqual(self.post("profile-matcher/apply", {**payload, "replace": True}, Client()).status_code, 409)
        applied = self.post("profile-matcher/apply", {**payload, "replace": True})
        self.assertEqual(applied.status_code, 200, applied.content)
        self.assertNotIn("allocation", applied.json())
        self.assertTrue(self.client.get("/api/draft/").json()["profile_match"]["applied"])
        saved = applied.json()["application"]["details"]
        self.assertEqual(saved["quotas"], {f"profile:{row['profile_id']}": str(row["seats"]) for row in allocation})
        details["team"]["seats"] = "24"
        self.post("draft/details", {"application_id": application.pk, "details": details})
        self.assertEqual(self.post("profile-matcher/apply", {**payload, "replace": True}).status_code, 409)
        self.assertIsNone(self.client.get("/api/draft/").json()["profile_match"])

    def test_draft_details_restore_without_calling_ai(self):
        details = valid_details()
        details["applicant"]["email"] = "unfinished@"
        details["partners"].append({"company": "Вторая организация"})
        details["leader"] = {"mode": "candidate", "telegram": "@test"}
        response = self.post("draft/details", {"details": details})
        self.assertEqual(response.status_code, 200, response.content)
        draft = response.json()["application"]
        self.assertEqual(draft["details"], self.client.get("/api/draft/").json()["application"]["details"])
        self.assertEqual(draft["details"]["applicant"]["email"], "unfinished@")
        self.assertEqual(draft["details"]["partners"][1]["company"], "Вторая организация")
        foreign = self.post("draft/details", {"application_id": draft["id"], "details": {}}, Client())
        self.assertEqual(foreign.status_code, 409)
        self.review_complete.assert_not_called()
        self.review(self.fields)
        self.assertEqual(self.client.get("/api/draft/").json()["application"]["details"], draft["details"])

    def test_validates_consent_partners_candidate_and_seats(self):
        self.review(self.fields)
        payload = self.payload(self.match(), ids=[])
        details = payload["details"]
        details["applicant"]["consent"] = False
        details["partners"] = []
        details["leader"] = {"mode": "candidate"}
        details["team"]["seats"] = "20"
        response = self.post("submit", payload)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(set(response.json()["errors"]), {
            "applicant-consent", "partners", "leader-name", "leader-workplace",
            "leader-phone", "leader-email", "quotas",
        })
        details["applicant"]["consent"] = True
        details["partners"] = valid_details()["partners"]
        details["leader"] = {"mode": "candidate", **{
            name: details["applicant"][name] for name in ("name", "workplace", "phone", "email")
        }}
        details["quotas"] = {"any": "5", "892": "10", "893": "5"}
        response = self.post("submit", payload)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(ProjectApplication.objects.get().details["quotas"], {"any": 5, "892": 10, "893": 5})
        self.assertEqual(ProjectApplication.objects.get().details["team"]["seats"], 20)
        self.assertEqual(ProjectApplication.objects.get().details["support"]["kinds"], details["support"]["kinds"])
        self.assertEqual(self.post("submit", payload).status_code, 200)

    def test_pending_match_is_reused_and_blocks_text_changes(self):
        self.review(self.fields)
        key = uuid4()

        def model_completion(messages, *, response_format):
            replay = self.match(key=key)
            self.assertEqual(replay.status_code, 202)
            changed = {**self.fields, "title": "Другой проект"}
            self.assertEqual(self.post("review", editor_payload(self.client, changed)).status_code, 409)
            self.assertEqual(self.post("submit", self.payload(replay)).status_code, 409)
            return self.match_complete.return_value

        self.match_complete.side_effect = model_completion
        matched = self.match(key=key)
        self.assertEqual(matched.status_code, 200, matched.content)
        self.match_complete.assert_called_once()

    def test_guest_revision(self):
        self.check_revision(False)

    def test_owner_revision(self):
        self.check_revision(True)

    def check_revision(self, logged_in):
        from urllib.parse import urlsplit
        from django.core import mail
        from django.urls import reverse
        from users.models import User
        from showcase.models import Project

        if logged_in:
            owner = User.objects.create_user(email="owner@example.test", first_name="Анна", last_name="Иванова")
            self.client.force_login(owner)
        self.review(self.fields)
        payload = self.payload(self.match())
        payload["details"]["quotas"] = {"any": "25"}
        self.assertEqual(self.post("submit", payload).status_code, 200)
        application = ProjectApplication.objects.get()
        case = application.approval
        staff = Client()
        staff.force_login(User.objects.create_user(email="cpd@example.test", role="admin"))
        url = reverse("admin:applications_approval_change", args=[case.pk])
        marker = staff.get(url).context["marker"]
        with self.captureOnCommitCallbacks(execute=True):
            result = staff.post(url, {"operation": "decision", "marker": marker,
                                      "action": "return", "reason": "Уточните бюджет"})
            self.assertEqual(result.status_code, 302)
            self.assertFalse(mail.outbox)
        self.assertEqual(mail.outbox[0].to, ["author@example.com"])
        returned = staff.get(url)
        self.assertContains(returned, 'type="hidden" name="operation" value="resend"')
        self.assertContains(returned, "data-return-submit")
        self.assertContains(returned, "approval-plan.js")
        self.assertContains(returned, "approval-plan.css")
        with self.captureOnCommitCallbacks(execute=True):
            for _ in range(2):
                staff.post(url, {"operation": "resend", "version": 1})
        self.assertEqual(len(mail.outbox), 2)
        link = urlsplit(next(line for line in mail.outbox[0].body.splitlines() if line.startswith("http"))).path
        author = Client()
        if logged_in:
            author.force_login(owner)
        else:
            self.assertEqual(author.get(link).status_code, 302)
        self.assertContains(author.get(reverse("author_revision", args=[case.pk])), "Уточните бюджет")
        self.assertEqual(author.post(reverse("author_prepare_revision", args=[case.pk])).status_code, 200)
        headers = {"HTTP_X_APPLICATION_REVISION": str(case.pk)}
        data = author.get("/api/draft/", **headers).json()["application"]
        payload.update(details=data["details"], match_id=None, author_reply="Исправлено")
        payload["details"]["project"]["budget"] = "1800"
        payload["details"]["applicant"]["email"] = "changed@example.test"
        for _ in range(2):
            response = author.post("/api/submit/", payload, content_type="application/json", **headers)
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["application_number"], application.pk)
        case.refresh_from_db()
        self.assertEqual((case.number, case.stage, case.author_email), (2, "cpd", "author@example.com"))
        self.assertFalse(Project.objects.exists())
        application.refresh_from_db()
        from applications.matching import confirmed_matches
        for version in case.versions.all():
            self.assertEqual(confirmed_matches(version)[0].get("applicant"), owner.pk if logged_in else None)
            if logged_in:
                self.assertEqual(version.details["applicant"]["name"], "Иванова Анна")
        self.assertEqual(application.preliminary_budget, 1800)
        self.assertEqual(case.versions.get(number=1).details["project"]["budget"], 0)
        self.assertEqual(author.get(link).status_code, 404)
        self.assertEqual(author.get(reverse("author_revision", args=[case.pk])).status_code, 404)
        self.assertContains(staff.get(url), "Исправлено")
