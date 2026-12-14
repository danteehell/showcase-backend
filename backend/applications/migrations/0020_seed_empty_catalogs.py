from django.db import migrations


def seed(apps, schema_editor):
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

    # Academic data is now seeded by users.0015 from the versioned SQL catalog.


class Migration(migrations.Migration):
    dependencies = [("applications", "0019_application_owner")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
