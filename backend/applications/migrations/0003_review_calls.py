import django.db.models.deletion
import django.utils.timezone
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('applications', '0002_require_complete_application'),
    ]

    operations = [
        migrations.CreateModel(
            name='ReviewCall',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('stage', models.CharField(default='review', max_length=24)),
                ('status', models.CharField(choices=[('running', 'Выполняется'), ('success', 'Успешно'), ('error', 'Ошибка')], default='running', max_length=12)),
                ('operation_key', models.UUIDField(default=uuid.uuid4)),
                ('provider', models.CharField(max_length=255)),
                ('model', models.CharField(max_length=255)),
                ('application_fields', models.JSONField()),
                ('request', models.JSONField()),
                ('response', models.TextField(null=True)),
                ('error', models.TextField(blank=True)),
                ('started_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('finished_at', models.DateTimeField(null=True)),
                ('input_tokens', models.PositiveBigIntegerField(null=True)),
                ('output_tokens', models.PositiveBigIntegerField(null=True)),
                ('cost_usd', models.DecimalField(decimal_places=12, max_digits=24, null=True)),
                ('application', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='llm_calls', to='applications.application')),
            ],
            options={
                'db_table': 'llm_calls',
                'constraints': [models.UniqueConstraint(fields=('application', 'stage', 'operation_key'), name='unique_llm_operation'), models.UniqueConstraint(condition=models.Q(('status', 'running')), fields=('application', 'stage'), name='one_running_llm_stage')],
            },
        ),
    ]
