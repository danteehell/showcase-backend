import json
import os
from unittest.mock import patch
from uuid import uuid4

from django.test import Client, TestCase
from django.urls import reverse

from ai.contracts import ChatError, ChatReply
from showcase.models import ProjectApplication
from applications.review_schema import editing_response_format


FIELD_LIMITS = {
    "title": (5, 80),
    "relevance": (50, 1500),
    "problem": (50, 1500),
    "goal": (50, 1000),
    "tasks": (50, 1500),
    "result": (50, 1000),
}


def valid_fields():
    return {field: field.ljust(minimum, "я") for field, (minimum, _) in FIELD_LIMITS.items()}


def model_reply(content):
    envelope = {"choices": [{"message": {"content": content}}]}
    return ChatReply(content=content, raw_response=json.dumps(envelope))


def editor_reply(*, fields=FIELD_LIMITS, **entries):
    result = {name: {"status": "unchanged", "text": "", "questions": [], "problems": []} for name in fields}
    for name, entry in entries.items():
        problems = (
            [{"comment": "В исходном тексте не указан итог проекта.", "related_field": ""}]
            if entry["status"] == "revision" else []
        )
        result[name] = {"problems": problems, **entry}
    return model_reply(json.dumps({"fields": result}))


def editor_payload(browser, fields):
    draft = browser.get("/api/draft/").json()
    return {
        "fields": fields,
        "application_id": (draft["application"] or {}).get("id"),
        "session_id": (draft.get("editing") or {}).get("id"),
        "revision": (draft.get("editing") or {}).get("revision"),
    }


class DraftAndReviewTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "AI_MODEL": "test-model",
            "AI_BASE_URL": "https://test.invalid/v1",
            "AI_API_KEY": "test-key",
        }))
        factory = self.enterContext(patch("applications.reviews.get_chat_client"))
        self.complete = factory.return_value.complete
        self.complete.return_value = editor_reply()

    def review(self, fields, key=None, browser=None, **headers):
        browser = browser or self.client
        return self.post_review(editor_payload(browser, fields), key, browser, **headers)

    def post_review(self, payload, key=None, browser=None, **headers):
        return (browser or self.client).post(
            "/api/review/", payload, content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=str(key or uuid4()), **headers,
        )

    def decide(self, payload, name, action, browser=None):
        return (browser or self.client).post(
            "/api/review/decision/", {**payload, "field": name, "action": action},
            content_type="application/json",
        )

    def test_reading_form_and_editing_locally_leave_no_draft(self):
        for _ in range(2):
            self.assertEqual(self.client.get("/api/draft/").json(), {"application": None})
        response = self.client.patch("/api/draft/", {"title": "текст"}, content_type="application/json")
        self.assertEqual(response.status_code, 405)
        self.assertFalse(ProjectApplication.objects.exists())
        self.complete.assert_not_called()

    def test_cancel_removes_owned_draft_and_its_editing_calls(self):
        self.assertEqual(self.review(valid_fields()).status_code, 200)
        application = ProjectApplication.objects.get()
        url = f"/api/draft/{application.pk}/cancel/"
        self.assertEqual(Client().post(url).status_code, 200)
        self.assertTrue(ProjectApplication.objects.filter(pk=application.pk).exists())
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertFalse(ProjectApplication.objects.filter(pk=application.pk).exists())
        self.assertFalse(application.llm_calls.exists())
        self.assertEqual(self.client.get("/api/draft/").json(), {"application": None})
        self.assertEqual(self.review(valid_fields()).status_code, 200)

    def test_cancel_preserves_submitted_application(self):
        self.assertEqual(self.review(valid_fields()).status_code, 200)
        application = ProjectApplication.objects.get()
        application.intake_status = ProjectApplication.IntakeStatus.SUBMITTED_BY_AUTHOR
        application.save(update_fields=["intake_status"])
        response = self.client.post(f"/api/draft/{application.pk}/cancel/")
        self.assertEqual(response.status_code, 409)
        self.assertTrue(ProjectApplication.objects.filter(pk=application.pk).exists())

    def test_invalid_review_reports_all_field_errors_without_saving(self):
        for fields in ({}, dict.fromkeys(FIELD_LIMITS, " ")):
            with self.subTest(fields=fields):
                response = self.review(fields)
                self.assertEqual(response.status_code, 400)
                errors = response.json()["errors"]
                self.assertEqual(set(errors), set(FIELD_LIMITS))
                self.assertTrue(all(isinstance(messages, list) and messages for messages in errors.values()))
        for name, (minimum, maximum) in FIELD_LIMITS.items():
            for value in (None, 7, "я" * (minimum - 1), "я" * (maximum + 1)):
                with self.subTest(field=name, value_type=type(value).__name__):
                    response = self.review({**valid_fields(), name: value})
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(name, response.json()["errors"])
        self.assertFalse(ProjectApplication.objects.exists())
        self.complete.assert_not_called()

    def test_first_valid_review_saves_normalized_fields_for_its_session(self):
        fields = valid_fields()
        response = self.review({**fields, "title": f"  {fields['title']}  "})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["status"], "success")
        self.complete.assert_called_once()
        self.assertEqual(self.complete.call_args.kwargs["response_format"], editing_response_format(FIELD_LIMITS))
        system, user_message = self.complete.call_args.args[0]
        self.assertEqual(user_message["role"], "user")
        self.assertEqual(user_message["content"], "\n\n".join(
            f"{ProjectApplication._meta.get_field('expected_result' if name == 'result' else name).verbose_name} ({name})\n{value}"
            for name, value in fields.items()
        ))
        self.assertNotIn("<application_data>", system["content"])
        self.assertNotIn("Редактирование после уточнений", system["content"])
        self.assertIn("Сопоставь актуальность с проблемой", system["content"])
        application = ProjectApplication.objects.get()
        self.assertEqual(application.llm_calls.get().request["response_format"], editing_response_format(FIELD_LIMITS))
        self.assertEqual(self.client.get("/api/draft/").json()["application"], {
            "id": application.pk, "status": "draft", "fields": fields, "details": {},
        })
        self.assertEqual(Client().get("/api/draft/").json(), {"application": None})

    def test_replay_from_another_tab_does_not_spend_a_check(self):
        fields = valid_fields()
        key = uuid4()
        payload = editor_payload(self.client, fields)
        first = self.post_review(payload, key)
        self.assertEqual(first.status_code, 200, first.content)
        tab = Client()
        tab.cookies.update(self.client.cookies)
        replay = self.post_review(payload, key, tab)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json(), first.json())
        self.complete.assert_called_once()
        self.assertEqual(ProjectApplication.objects.count(), 1)

    def test_failed_provider_call_saves_fields_and_does_not_spend_a_check(self):
        fields = valid_fields()
        self.complete.side_effect = [ChatError("Ошибка сервиса"), self.complete.return_value]
        failed = self.review(fields)
        self.assertEqual(failed.status_code, 502, failed.content)
        self.assertEqual(self.client.get("/api/draft/").json()["application"]["fields"], fields)
        retry = self.review(fields)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(retry.json()["status"], "success")
        self.assertEqual(self.complete.call_count, 2)
        self.assertEqual(ProjectApplication.objects.count(), 1)

    def test_invalid_model_output_does_not_spend_a_check(self):
        fields = valid_fields()
        self.complete.side_effect = [model_reply("{}"), self.complete.return_value]
        failed = self.review(fields)
        self.assertEqual(failed.status_code, 502, failed.content)
        retry = self.review(fields)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(retry.json()["status"], "success")

    def test_form_token_after_login_and_logout(self):
        from users.models import User

        browser = Client(enforce_csrf_checks=True)
        browser.get("/")
        storage = browser.session["form_storage"]
        old_token = browser.cookies["csrftoken"].value
        user = User.objects.create_user(email="login@example.test", password="test-password", role="admin")
        login = browser.post(reverse("admin:login"), {"username": user.email, "password": "test-password"},
                             HTTP_X_CSRFTOKEN=old_token)
        self.assertEqual(login.status_code, 302)

        def save(token):
            return browser.post("/api/draft/details/", {"details": {}}, content_type="application/json",
                                HTTP_X_CSRFTOKEN=token)

        self.assertEqual(save(old_token).status_code, 403)
        url = "/api/draft/form-token/"
        refreshed = browser.get(url, HTTP_X_FORM_STORAGE=storage)
        self.assertEqual(refreshed.status_code, 200)
        token = refreshed.json()["token"]
        self.assertEqual(save(token).status_code, 200)
        self.assertEqual(self.review(valid_fields(), browser=browser, HTTP_X_CSRFTOKEN=token).status_code, 200)
        browser.logout()
        browser.get("/")
        self.assertEqual(browser.get(url, HTTP_X_FORM_STORAGE=storage).status_code, 403)

    def test_browser_uses_csrf_cookie_from_empty_draft(self):
        browser = Client(enforce_csrf_checks=True)
        browser.get("/api/draft/")
        denied = self.review(valid_fields(), browser=browser)
        self.assertEqual(denied.status_code, 403)
        self.complete.assert_not_called()
        accepted = self.review(
            valid_fields(), browser=browser, HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
        )
        self.assertEqual(accepted.status_code, 200, accepted.content)

    def test_invalid_second_review_preserves_saved_text(self):
        fields = valid_fields()
        accepted = self.review(fields)
        self.assertEqual(accepted.status_code, 200, accepted.content)
        rejected = self.review({**fields, "goal": " "})
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(self.client.get("/api/draft/").json()["application"]["fields"], fields)
        self.complete.assert_called_once()

    def test_reusing_key_for_other_text_preserves_original_review(self):
        fields = valid_fields()
        key = uuid4()
        original = self.review(fields, key)
        self.assertEqual(original.status_code, 200, original.content)
        conflicting = self.review({**fields, "title": "Изменённый проект"}, key)
        self.assertEqual(conflicting.status_code, 409)
        self.assertEqual(self.client.get("/api/draft/").json()["application"]["fields"], fields)
        self.complete.assert_called_once()

    def test_new_versions_have_no_attempt_limit_and_reuse_completed_text(self):
        base = valid_fields()
        variants = [{**base, "title": f"Проект {attempt}"} for attempt in range(4)]
        for fields in [*variants, variants[0]]:
            response = self.review(fields)
            self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.complete.call_count, 4)

    def test_duplicate_while_provider_is_running_returns_same_operation(self):
        fields = valid_fields()
        key = uuid4()
        self.client.get("/api/draft/")
        second_tab = Client()
        second_tab.cookies.update(self.client.cookies)
        replay_states = []
        resumed_payloads = []
        payload = editor_payload(self.client, fields)

        def complete_while_other_tab_retries(messages, *, response_format):
            replay = self.post_review(payload, browser=second_tab)
            self.assertEqual(replay.status_code, 202, replay.content)
            replay_states.append(replay.json())
            resumed = editor_payload(second_tab, fields)
            resumed_payloads.append(resumed)
            retry = self.post_review(resumed, browser=second_tab)
            self.assertEqual(retry.status_code, 202, retry.content)
            self.assertEqual(retry.json(), replay.json())
            return self.complete.return_value

        self.complete.side_effect = complete_while_other_tab_retries
        completed = self.post_review(payload, key)
        self.assertEqual(completed.status_code, 200, completed.content)
        self.assertEqual(replay_states[0]["id"], completed.json()["id"])
        resumed = self.post_review(resumed_payloads[0], key, second_tab)
        self.assertEqual(resumed.json(), completed.json())
        self.complete.assert_called_once()


    def test_mixed_round_keeps_applied_fields_when_answers_are_sent(self):
        fields = valid_fields()
        goal = "Создать прототип системы для совместной работы над заявками."
        question = "Какой результат должен получить заказчик?"
        result = "Заказчик получит рабочий прототип и руководство пользователя."
        self.complete.side_effect = [
            editor_reply(
                goal={
                    "status": "revision", "text": goal, "questions": [],
                    "problems": [{"comment": "Цель не отвечает на заявленную проблему.", "related_field": "problem"}],
                },
                result={"status": "questions", "text": "", "questions": [question]},
            ),
            ChatError("Временная ошибка"),
            editor_reply(fields=["result"], result={"status": "revision", "text": result, "questions": []}),
        ]
        self.assertEqual(self.review(fields).status_code, 200)
        initial = editor_payload(self.client, fields)
        editing = self.client.get("/api/draft/").json()["editing"]
        self.assertEqual(editing["fields"]["goal"]["problems"], [
            {"comment": "Цель не отвечает на заявленную проблему.", "related_field": "problem"},
        ])
        self.assertEqual(self.decide(initial, "goal", "applied", Client()).status_code, 404)
        applied = self.decide(initial, "goal", "applied")
        self.assertEqual(applied.status_code, 200, applied.content)
        self.assertEqual(self.decide(initial, "goal", "applied").json(), applied.json())
        self.assertEqual(self.decide(initial, "goal", "skipped").status_code, 409)
        self.assertEqual(applied.json()["application"]["fields"]["goal"], goal)
        self.assertFalse(applied.json()["editing"]["can_proceed"])

        updated = {**fields, "goal": goal}
        payload = {**editor_payload(self.client, updated), "answers": {"result": ["Прототип и руководство"]}}
        self.assertEqual(self.post_review(payload).status_code, 502)
        failed = self.client.get("/api/draft/").json()["editing"]
        self.assertEqual(failed["answers"], payload["answers"])
        self.assertEqual(failed["fields"]["goal"]["status"], "applied")
        self.assertEqual(self.post_review(payload).status_code, 200)
        replay = self.post_review(payload)
        self.assertEqual(replay.status_code, 200, replay.content)
        self.assertEqual(self.complete.call_count, 3)
        system, user_message = self.complete.call_args.args[0]
        self.assertEqual(system["role"], "system")
        self.assertIn("Редактирование после уточнений", system["content"])
        self.assertIn("Поля для редактирования: result.", system["content"])
        self.assertNotIn("Прототип и руководство", system["content"])
        self.assertEqual(user_message["role"], "user")
        self.assertIn(fields["goal"], user_message["content"])
        self.assertIn(f"Вопрос: {question}\nОтвет автора: Прототип и руководство", user_message["content"])
        self.assertIn(f"Цель (goal)\n{goal}", user_message["content"])
        self.assertNotIn("Поля для редактирования:", user_message["content"])

        current = editor_payload(self.client, updated)
        self.assertEqual(current["session_id"], initial["session_id"])
        self.assertEqual(self.decide(initial, "result", "applied").status_code, 409)
        skipped = self.decide(current, "result", "skipped")
        self.assertEqual(skipped.status_code, 200, skipped.content)
        self.assertTrue(skipped.json()["editing"]["can_proceed"])
        self.assertEqual(skipped.json()["application"]["fields"], updated)

    def test_later_questions_continue_with_accumulated_answers(self):
        fields = valid_fields()
        self.complete.side_effect = [
            editor_reply(result={"status": "questions", "text": "", "questions": ["Какой продукт?"]}),
            editor_reply(fields=["result"], result={
                "status": "questions", "text": "", "questions": ["Для какой аудитории?"],
            }),
            editor_reply(fields=["result"]),
        ]
        self.assertEqual(self.review(fields).status_code, 200)
        for answer in ("Учебный сервис", "Для студентов"):
            payload = {**editor_payload(self.client, fields), "answers": {"result": [answer]}}
            self.assertEqual(self.post_review(payload).status_code, 200)
        messages = self.complete.call_args.args[0]
        self.assertEqual([message["role"] for message in messages], ["system", "user"])
        self.assertIn("Ответ автора: Учебный сервис", messages[1]["content"])
        self.assertIn("Ответ автора: Для студентов", messages[1]["content"])
        self.assertTrue(self.client.get("/api/draft/").json()["editing"]["can_proceed"])

    def test_legacy_draft_keeps_text_and_uses_new_editor(self):
        fields = valid_fields()
        self.client.get("/api/draft/")
        application = ProjectApplication.objects.create(session_key=self.client.session.session_key, **fields)
        legacy = application.llm_calls.create(
            stage="review", status="success", request={}, response="old-format",
            model="test-model", provider="test-provider", application_fields=fields,
        )
        before = self.client.get("/api/draft/").json()
        self.assertEqual(before["application"]["fields"], fields)
        self.assertIsNone(before["editing"])
        self.assertEqual(self.review(fields).status_code, 200)
        self.assertTrue(application.llm_calls.filter(pk=legacy.pk).exists())
