from itertools import batched

from django.db import migrations, models

from ai.responses import usage_fields


OLD_FORMAT = "### Формат ответа\n\nВерни только JSON-массив целых чисел. Если подходящих профилей нет, верни `[]`."


def backfill_cache_tokens(apps, schema_editor):
    calls = apps.get_model("applications", "ReviewCall").objects.using(schema_editor.connection.alias)
    saved = calls.exclude(response__isnull=True).only("id", "response").order_by("pk")
    for batch in batched(saved.iterator(), 200):
        changed = []
        for call in batch:
            read = usage_fields(call.response).get("cache_read_tokens")
            if read is not None:
                call.cache_read_tokens = read
                changed.append(call)
        if changed:
            calls.bulk_update(changed, ["cache_read_tokens"])


def remove_old_match_format(apps, schema_editor):
    prompts = apps.get_model("applications", "PromptTexts").objects.using(schema_editor.connection.alias)
    current = prompts.get(pk=1).profile_matcher
    if OLD_FORMAT in current:
        prompts.filter(pk=1).update(profile_matcher=current.replace(OLD_FORMAT, "").rstrip() + "\n")


class Migration(migrations.Migration):
    dependencies = [("applications", "0005_admin_model_labels")]

    operations = [
        migrations.AddField(
            model_name="reviewcall",
            name="cache_read_tokens",
            field=models.PositiveBigIntegerField("Cached input tokens", null=True),
        ),
        migrations.RunPython(backfill_cache_tokens, migrations.RunPython.noop),
        migrations.RunPython(remove_old_match_format, migrations.RunPython.noop),
    ]
