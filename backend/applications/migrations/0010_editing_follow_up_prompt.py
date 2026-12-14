import re
from pathlib import Path

from django.db import migrations, models


def split_editing_prompt(apps, schema_editor):
    directory = Path(__file__).resolve().parents[1] / "data" / "prompts"
    queryset = apps.get_model("applications", "PromptTexts").objects.using(
        schema_editor.connection.alias
    ).filter(pk=1)
    prompts = queryset.get()
    editing = re.sub(
        r"^### Пример редактирования после общего уточнения\n.*?(?=^#{1,3} |\Z)",
        "", prompts.editing, flags=re.MULTILINE | re.DOTALL,
    )
    editing = re.sub(
        r"^- При уточнении учитывай предыдущие ответы[^\n]*\n",
        "- Избегай переносов, при которых принятие одной правки приводит к потере факта или требует обязательного принятия другой.\n",
        editing, flags=re.MULTILINE,
    )
    editing = editing.replace(
        "Текст заявки и ответы автора служат источниками сведений о проекте.",
        "Текст заявки служит источником сведений о проекте.",
    ).replace(
        "без требований, на которые автор уже ответил",
        "только о фактах, которых не хватает для редакции",
    )
    queryset.update(
        editing=editing.rstrip() + "\n",
        editing_follow_up=(directory / "editing_follow_up.md").read_text(encoding="utf-8"),
    )


class Migration(migrations.Migration):
    dependencies = [("applications", "0009_distinguish_goal_and_result")]
    operations = [
        migrations.AddField(
            model_name="prompttexts",
            name="editing_follow_up",
            field=models.TextField(default=""),
            preserve_default=False,
        ),
        migrations.RunPython(split_editing_prompt, migrations.RunPython.noop),
    ]
