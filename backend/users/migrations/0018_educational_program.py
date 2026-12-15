import django.db.models.deletion
from django.core.management.color import no_style
from django.db import migrations, models


def reset_program_ids(apps, schema_editor):
    program = apps.get_model("users", "EducationalProgram")
    for sql in schema_editor.connection.ops.sequence_reset_sql(no_style(), [program]):
        schema_editor.execute(sql)


class Migration(migrations.Migration):
    dependencies = [("users", "0017_rectorate_labels")]
    operations = [
        migrations.AlterModelTable(name="studyprofile", table="users_studyprofile"),
        migrations.RenameModel(old_name="StudyProfile", new_name="EducationalProgram"),
        migrations.AlterModelOptions(
            name='educationalprogram',
            options={'ordering': ['id'], 'verbose_name': 'Образовательная программа', 'verbose_name_plural': 'Образовательные программы'},
        ),
        migrations.AlterField(
            model_name='educationalprogram',
            name='id',
            field=models.AutoField(primary_key=True, serialize=False),
        ),
        migrations.AlterField(
            model_name='educationalprogram',
            name='name',
            field=models.CharField(max_length=255, verbose_name='Название образовательной программы'),
        ),
        migrations.AlterField(
            model_name='educationalprogram',
            name='specialty',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='users.specialty', verbose_name='Направление подготовки'),
        ),
        migrations.RunPython(reset_program_ids, migrations.RunPython.noop),
    ]
