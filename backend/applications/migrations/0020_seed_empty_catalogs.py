from django.db import migrations


def seed(apps, schema_editor):
    from applications.profile_catalog import FACULTY_NAMES, PROFILES, SPECIALTIES

    db = schema_editor.connection.alias
    categories = apps.get_model("showcase", "FilterCategory").objects.using(db)
    options = apps.get_model("showcase", "FilterOption").objects.using(db)
    for name, labels in {
        "Тип": ["Научный", "Индустриальный", "Инициативный", "Стратегический"],
        "Тематика": ["IT", "Дизайн", "Мультимедиа", "Соцтех", "Стратегические проекты",
                     "Технология", "Транспорт", "Урбанистика", "Химбиотех"],
    }.items():
        category, created = categories.get_or_create(name=name)
        if created:
            for label in labels:
                options.create(category=category, name=label)

    faculties = apps.get_model("users", "Faculty").objects.using(db)
    specialties = apps.get_model("users", "Specialty").objects.using(db)
    if specialties.exists():
        return
    for code in sorted({profile["code"] for profile in PROFILES}):
        names = {FACULTY_NAMES[p["faculty"]] for p in PROFILES if p["code"] == code}
        name = names.pop() if len(names) == 1 else "Межфакультетские направления"
        faculty, _ = faculties.get_or_create(name=name)
        specialties.create(code=code, name=SPECIALTIES[code], faculty=faculty)


class Migration(migrations.Migration):
    dependencies = [("applications", "0019_application_owner")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
