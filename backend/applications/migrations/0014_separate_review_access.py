from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("applications", "0013_approval_workflow")]

    # Staff access belongs to users in the integrated backend.
    operations = []
