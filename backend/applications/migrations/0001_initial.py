import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='Application',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('session_key', models.CharField(db_index=True, max_length=40)),
                ('status', models.CharField(choices=[('draft', 'Черновик'), ('submitted_by_author', 'Отправлено автором')], default='draft', max_length=24)),
                ('title', models.CharField(blank=True, max_length=80, validators=[django.core.validators.MinLengthValidator(5)], verbose_name='Название проекта')),
                ('relevance', models.TextField(blank=True, max_length=1500, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Актуальность')),
                ('problem', models.TextField(blank=True, max_length=1500, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Проблема')),
                ('goal', models.TextField(blank=True, max_length=1000, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Цель')),
                ('tasks', models.TextField(blank=True, max_length=1500, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Ключевые задачи')),
                ('result', models.TextField(blank=True, max_length=1000, validators=[django.core.validators.MinLengthValidator(50)], verbose_name='Ожидаемый продуктовый результат')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'applications',
                'constraints': [models.UniqueConstraint(condition=models.Q(('status', 'draft')), fields=('session_key',), name='one_draft_per_session')],
            },
        ),
    ]
