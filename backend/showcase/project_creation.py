from .models import Project, ProjectListItem, ProjectPartner


def create_project_from_application(application, *, curator, organizations):
    """Called with the application locked during final approval."""
    if application.project_id:
        return application.project

    project = Project.objects.create(
        is_published=False,
        curator=curator,
        support_kinds=application.support_kinds,
        support_details=application.support_details,
        title=application.title,
        short_description=application.short_description,
        relevance=application.relevance,
        problem=application.problem,
        goal=application.goal,
        tasks=application.tasks,
        expected_result=application.expected_result,
        type=application.type,
        theme=application.theme,
        duration=application.duration,
        first_name=application.first_name,
        workplace=application.workplace,
        contact_email=application.contact_email,
        phone=application.phone,
        mag_profile=application.mag_profile,
        telegram_profile=application.telegram_profile,
        preliminary_budget=application.preliminary_budget,
        spots_remaining=0,
        is_active=False,
    )

    project.specialties.set(
        application.specialties.all()
    )

    if application.tasks and application.tasks.strip():
        ProjectListItem.objects.create(
            project=project,
            type="tasks",
            text=application.tasks,
        )

    for partner_id, role in dict.fromkeys(organizations):
        ProjectPartner.objects.create(project=project, partner_id=partner_id, role=role)

    return project
