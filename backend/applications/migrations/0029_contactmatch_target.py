from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("applications", "0028_merge_project_applications")]

    operations = [
        migrations.AddField(
            model_name="contactmatch",
            name="target",
            field=models.CharField(
                choices=[("both", "Заявитель и кандидат"), ("applicant", "Заявитель"),
                         ("leader", "Кандидат в руководители")],
                max_length=12, editable=False, default="both",
            ),
            preserve_default=False,
        ),
    ]
