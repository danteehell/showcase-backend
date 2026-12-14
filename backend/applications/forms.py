import json

from django import forms
from django.core.exceptions import ValidationError

from showcase.models import APPLICATION_FIELDS


class ApplicationFieldsForm(forms.Form):
    title = forms.CharField(label="Название проекта", min_length=5, max_length=80)
    relevance = forms.CharField(label="Актуальность", min_length=50, max_length=1500, widget=forms.Textarea)
    problem = forms.CharField(label="Проблема", min_length=50, max_length=1500, widget=forms.Textarea)
    goal = forms.CharField(label="Цель", min_length=50, max_length=1000, widget=forms.Textarea)
    tasks = forms.CharField(label="Ключевые задачи", min_length=50, max_length=1500, widget=forms.Textarea)
    result = forms.CharField(label="Ожидаемый продуктовый результат", min_length=50, max_length=1000, widget=forms.Textarea)


def json_object(body):
    try:
        values = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise ValidationError({"__all__": ["Некорректный JSON."]}) from error
    if not isinstance(values, dict):
        raise ValidationError({"__all__": ["Ожидался JSON-объект."]})

    return values


def validated_fields(values):
    if not isinstance(values, dict):
        raise ValidationError({"__all__": ["Ожидался объект с полями заявки."]})
    form = ApplicationFieldsForm(values)
    for name, value in values.items():
        if name not in APPLICATION_FIELDS:
            form.add_error(None, "Передано неизвестное поле заявки.")
        elif not isinstance(value, str):
            form.add_error(name, "Ожидалась строка.")
        elif any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            form.add_error(name, "Некорректная кодировка текста.")
    if not form.is_valid():
        raise ValidationError(form.errors.as_data())
    return form.cleaned_data
