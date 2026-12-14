from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("applications", "0003_review_calls")]

    operations = [
        migrations.AddField(
            model_name="application",
            name="selected_profile_ids",
            field=models.JSONField(default=list),
        ),
        migrations.AddField(
            model_name="application",
            name="submitted_at",
            field=models.DateTimeField(null=True),
        ),
    ]
