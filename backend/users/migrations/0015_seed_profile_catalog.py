from pathlib import Path

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("users", "0014_legacyquota_faculty_abbreviation_studyprofile")]
    operations = [
        migrations.RunSQL(
            (Path(__file__).parent / "sql" / "0015_profile_catalog.sql").read_text(encoding="utf-8"),
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
