from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import migrations


def normalize_draft_budgets(apps, schema_editor):
    application = apps.get_model("applications", "Application")
    drafts = application.objects.using(schema_editor.connection.alias).filter(status="draft")
    for draft in drafts.iterator(chunk_size=500):
        project = draft.details.get("project", {})
        previous = project.get("budget")
        if not isinstance(previous, str) or "." not in previous:
            continue
        try:
            value = Decimal(previous)
        except InvalidOperation:
            continue
        if value.is_finite() and 0 <= value <= 10**12:
            project["budget"] = str(int(value.to_integral_value(rounding=ROUND_HALF_UP)))
            draft.save(update_fields=["details"])


class Migration(migrations.Migration):
    dependencies = [("applications", "0014_separate_review_access")]
    operations = [migrations.RunPython(normalize_draft_budgets, migrations.RunPython.noop)]
