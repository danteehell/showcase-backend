from django.db import transaction
from showcase.models import Project, ProjectEnrollment
from users.models import User

with transaction.atomic():
    project = Project.objects.select_for_update().get(pk=41)

    if not project.is_active:
        raise ValueError("Проект неактивен")

    if project.spots_remaining < 5:
        raise ValueError(f"Недостаточно мест: {project.spots_remaining}")

    students = list(
        User.objects.select_for_update()
        .filter(
            role=User.Roles.STUDENT,
            is_active=True,
            project_enrollments__isnull=True,
        )
        .order_by("id")[:5]
    )

    if len(students) < 5:
        raise ValueError(f"Найдено только {len(students)} свободных студентов")

    for student in students:
        ProjectEnrollment.objects.create(
            project=project,
            student=student,
        )

    project.spots_remaining -= 5
    project.save(update_fields=["spots_remaining", "updated_at"])

    print(f"\nПроект: {project.title} (ID: {project.pk})")
    print("Успешно записаны:")

    for student in students:
        print(student.get_full_name(), student.email)

    print(f"Осталось мест: {project.spots_remaining}")
