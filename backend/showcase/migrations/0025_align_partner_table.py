from django.db import migrations


def align_partner_table(apps, schema_editor):
    # Existing installations applied the migrations replaced by 0024.
    model = apps.get_model("showcase", "ProjectPartner")
    old = "projects_projectpartner"
    tables = schema_editor.connection.introspection.table_names()
    if old in tables:
        schema_editor.alter_db_table(model, old, model._meta.db_table)


class Migration(migrations.Migration):
    dependencies = [("showcase", "0024_project_intake")]
    operations = [migrations.RunPython(align_partner_table, migrations.RunPython.noop)]
