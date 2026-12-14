from ai.contracts import required_object, strict_json_format

from showcase.models import APPLICATION_FIELDS


def editing_response_format(fields):
    entry = required_object({
        "status": {"type": "string", "enum": ["unchanged", "revision", "questions"]},
        "text": {"type": "string"},
        "problems": {"type": "array", "items": required_object({
            "comment": {"type": "string"},
            "related_field": {"type": "string", "enum": ["", *APPLICATION_FIELDS]},
        })},
        "questions": {"type": "array", "items": {"type": "string"}},
    })
    return strict_json_format("application_editing", {
        "fields": required_object({name: entry for name in fields}),
    })
