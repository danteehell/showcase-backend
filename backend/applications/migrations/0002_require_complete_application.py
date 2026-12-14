from pathlib import Path

import django.core.validators
from django.db import migrations, models


def initialize_prompts(apps, schema_editor):
    directory = Path(__file__).resolve().parents[1] / "data" / "prompts"
    values = {
        name: (directory / f"{name}.md").read_text(encoding="utf-8")
        for name in ("review", "profile_matcher", "profiles")
    }
    prompts = apps.get_model("applications", "PromptTexts")
    prompts.objects.using(schema_editor.connection.alias).create(pk=1, **values)


class Migration(migrations.Migration):

    dependencies = [
        ('applications', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='application',
            name='goal',
            field=models.TextField(max_length=1000, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Цель'),
        ),
        migrations.AlterField(
            model_name='application',
            name='problem',
            field=models.TextField(max_length=1500, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Проблема'),
        ),
        migrations.AlterField(
            model_name='application',
            name='relevance',
            field=models.TextField(max_length=1500, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Актуальность'),
        ),
        migrations.AlterField(
            model_name='application',
            name='result',
            field=models.TextField(max_length=1000, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Ожидаемый продуктовый результат'),
        ),
        migrations.AlterField(
            model_name='application',
            name='tasks',
            field=models.TextField(max_length=1500, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Ключевые задачи'),
        ),
        migrations.AlterField(
            model_name='application',
            name='title',
            field=models.CharField(max_length=80, validators=[django.core.validators.MinLengthValidator(5)], verbose_name='Название проекта'),
        ),
        migrations.CreateModel(
            name='PromptTexts',
            fields=[
                ('id', models.PositiveSmallIntegerField(default=1, primary_key=True, serialize=False)),
                ('review', models.TextField()),
                ('profile_matcher', models.TextField()),
                ('profiles', models.TextField()),
            ],
            options={
                'db_table': 'prompts',
                'constraints': [models.CheckConstraint(condition=models.Q(('id', 1)), name='single_prompt_row')],
            },
        ),
        migrations.RunPython(initialize_prompts, migrations.RunPython.noop),
    ]
