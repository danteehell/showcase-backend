from django.db import migrations


def merge_internship(apps, schema_editor):
    projects = apps.get_model("projects", "Project").objects.using(schema_editor.connection.alias)
    for project in projects.only("pk", "support_kinds", "internship").iterator():
        selected = "internships" in project.support_kinds
        if project.internship and not selected:
            projects.filter(pk=project.pk).update(support_kinds=[*project.support_kinds, "internships"])
        elif selected and not project.internship:
            projects.filter(pk=project.pk).update(internship=True)


class Migration(migrations.Migration):
    dependencies = [("projects", "0004_remove_project_partner_projectpartner")]
    operations = [migrations.RunPython(merge_internship, migrations.RunPython.noop)]
