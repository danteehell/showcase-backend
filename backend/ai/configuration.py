import os
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .chat_completions import ChatCompletionsClient
from .contracts import ChatClient


def required_setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"Задайте {name} для подключения к ИИ-сервису.")
    return value


def provider_name() -> str:
    try:
        address = urlsplit(required_setting("AI_BASE_URL"))
        if address.scheme in ("http", "https") and address.hostname:
            return address.hostname
    except ValueError:
        pass
    raise ImproperlyConfigured("AI_BASE_URL должен быть базовым HTTP(S)-адресом ИИ-сервиса.")


def get_chat_client() -> ChatClient:
    return ChatCompletionsClient(
        base_url=required_setting("AI_BASE_URL"),
        model=required_setting("AI_MODEL"),
        api_key=required_setting("AI_API_KEY"),
    )
