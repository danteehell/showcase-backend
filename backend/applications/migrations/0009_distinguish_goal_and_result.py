from pathlib import Path

from django.db import migrations


def update_editing_prompt(apps, schema_editor):
    path = Path(__file__).resolve().parents[1] / "data" / "prompts" / "editing.md"
    apps.get_model("applications", "PromptTexts").objects.using(
        schema_editor.connection.alias
    ).filter(pk=1).update(editing=path.read_text(encoding="utf-8"))


class Migration(migrations.Migration):
    dependencies = [("applications", "0008_detailed_editing_prompt")]
    operations = [migrations.RunPython(update_editing_prompt, migrations.RunPython.noop)]
