from pathlib import Path

from django.db import migrations, models


def initialize_editing_prompt(apps, schema_editor):
    prompt = Path(__file__).resolve().parents[1] / "data" / "prompts" / "editing.md"
    apps.get_model("applications", "PromptTexts").objects.using(
        schema_editor.connection.alias
    ).filter(pk=1).update(editing=prompt.read_text(encoding="utf-8"))


class Migration(migrations.Migration):
    dependencies = [("applications", "0006_llm_cache_tokens")]

    operations = [
        migrations.AddField(
            model_name="application",
            name="editing_session",
            field=models.JSONField(default=dict, blank=True),
        ),
        migrations.AddField(
            model_name="prompttexts",
            name="editing",
            field=models.TextField(default=""),
            preserve_default=False,
        ),
        migrations.RunPython(initialize_editing_prompt, migrations.RunPython.noop),
    ]
