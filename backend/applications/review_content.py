import json

from django.core.exceptions import ValidationError

from .forms import ApplicationFieldsForm, validated_fields
from showcase.models import APPLICATION_FIELDS


def application_text(fields):
    return "\n\n".join(
        f"{ApplicationFieldsForm.base_fields[name].label} ({name})\n{fields[name]}"
        for name in APPLICATION_FIELDS if name in fields
    )


def editing_messages(prompt, follow_up_prompt, original, current, clarifications, fields):
    user_sections = [application_text(original)]
    if clarifications:
        prompt = f"{prompt}\n\n{follow_up_prompt}\n\nПоля для редактирования: {', '.join(fields)}."
        changes = {name: current[name] for name in current if current[name] != original[name]}
        if changes:
            user_sections.append(f"Актуальный текст изменённых полей\n{application_text(changes)}")

        for index, clarification in enumerate(clarifications, start=1):
            grouped = {}
            for name, pairs in clarification.items():
                for pair in pairs:
                    key = (pair["question"], pair["answer"])
                    grouped.setdefault(key, []).append(name)
            answers = [
                f"Поля: {', '.join(names)}\nВопрос: {question}\nОтвет автора: {answer}"
                for (question, answer), names in grouped.items()
            ]
            user_sections.append(f"Уточнение {index}\n" + "\n\n".join(answers))

    return [
        {"role": "system", "content": prompt},
        {"role": "user", "content": "\n\n".join(user_sections)},
    ]


def parse_editing(content, expected_fields, current_fields):
    result = json.loads(content)
    if not isinstance(result, dict) or result.keys() != {"fields"}:
        raise ValueError("Ожидался объект fields.")
    fields = result["fields"]
    if not isinstance(fields, dict) or fields.keys() != set(expected_fields):
        raise ValueError("Ответ должен описывать все запрошенные поля.")

    entries = {}
    candidate = current_fields.copy()
    problems_by_field = {}
    for name in expected_fields:
        entry = fields[name]
        if not isinstance(entry, dict) or entry.keys() != {"status", "text", "questions", "problems"}:
            raise ValueError("Некорректная структура результата поля.")
        status, text, questions = entry["status"], entry["text"], entry["questions"]
        problems = entry["problems"]
        if not isinstance(text, str) or not isinstance(questions, list) or not isinstance(problems, list):
            raise ValueError("Некорректный тип текста или вопросов.")
        if status == "questions" and not text and not problems:
            if not 1 <= len(questions) <= 5 or any(
                not isinstance(question, str) or not 1 <= len(question.strip()) <= 500
                or any(0xD800 <= ord(char) <= 0xDFFF for char in question)
                for question in questions
            ):
                raise ValueError("Ожидалось от одного до пяти конкретных вопросов.")
            questions = [question.strip() for question in questions]
            if len(set(questions)) != len(questions):
                raise ValueError("Вопросы повторяются.")
            entries[name] = {"status": status, "questions": questions}
        elif status == "revision" and not questions:
            if not 1 <= len(problems) <= 5 or any(
                not isinstance(problem, dict) or problem.keys() != {"comment", "related_field"}
                or not isinstance(problem["comment"], str) or not 1 <= len(problem["comment"].strip()) <= 500
                or any(0xD800 <= ord(char) <= 0xDFFF for char in problem["comment"])
                or problem["related_field"] not in ("", *APPLICATION_FIELDS)
                or problem["related_field"] == name
                for problem in problems
            ):
                raise ValueError("Правка должна содержать от одного до пяти описаний проблем.")
            problems_by_field[name] = [
                {**problem, "comment": problem["comment"].strip()} for problem in problems
            ]
            if name == "title" and ("\n" in text or "\r" in text):
                raise ValueError("Название проекта должно занимать одну строку.")
            candidate[name] = text.replace("\r\n", "\n").replace("\r", "\n")
        elif status != "unchanged" or text or questions or problems:
            raise ValueError("Результат не соответствует типу поля.")

    try:
        normalized = validated_fields(candidate)
    except ValidationError as error:
        raise ValueError("Редакция не соответствует ограничениям формы.") from error

    for name in expected_fields:
        if name in entries:
            continue
        if normalized[name] == current_fields[name]:
            entries[name] = {"status": "unchanged"}
        else:
            entries[name] = {
                "status": "revision", "problems": problems_by_field[name], "text": normalized[name],
            }
    return entries
