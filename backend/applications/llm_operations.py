from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ai.contracts import ChatError
from ai.responses import usage_fields

from .review_models import ReviewCall


Status = ReviewCall.Status
RUNNING_TIMEOUT = timedelta(minutes=5)
OPERATION_HTTP_STATUS = {Status.SUCCESS: 200, Status.RUNNING: 202, Status.ERROR: 502}


def expire_running_calls(application):
    now = timezone.now()
    application.llm_calls.filter(
        status=Status.RUNNING, started_at__lt=now - RUNNING_TIMEOUT
    ).update(status=Status.ERROR, finished_at=now, error="Истекло время ожидания ответа.")


def complete_call(call, client, validate_content, invalid_response_message, *, on_success=None):
    raw = None
    error = ""
    try:
        reply = client.complete(
            call.request["messages"], response_format=call.request.get("response_format")
        )
        raw = reply.raw_response
        result = validate_content(reply.content)
    except ChatError as failure:
        raw = failure.raw_response
        error = str(failure)
    except (ValueError, RecursionError):
        error = invalid_response_message

    with transaction.atomic():
        updated = ReviewCall.objects.filter(pk=call.pk, status=Status.RUNNING).update(
            status=Status.ERROR if error else Status.SUCCESS,
            finished_at=timezone.now(),
            response=raw,
            error=error,
            **usage_fields(raw),
        )
        if updated and not error and on_success:
            on_success(result)
    call.refresh_from_db()
