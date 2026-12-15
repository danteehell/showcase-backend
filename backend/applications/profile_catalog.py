"""Read the live academic catalog without querying during Django startup."""
from users.models import EducationalProgram


def profiles():
    return EducationalProgram.objects.select_related("faculty", "specialty").order_by("id")


def profile_ids():
    return frozenset(EducationalProgram.objects.values_list("id", flat=True))


def specialty_map():
    return {item.pk: item.specialty for item in profiles()}


def _profile(item):
    return {"id": item.pk, "code": item.specialty.code, "name": item.name, "description": item.description}


def faculties():
    groups = {}
    for item in profiles():
        faculty = item.faculty
        group = groups.setdefault(faculty.pk, {
            "code": faculty.abbreviation, "name": faculty.name, "profiles": [],
        })
        group["profiles"].append(_profile(item))
    return list(groups.values())


def faculties_with_specialties():
    groups = {}
    for item in profiles():
        faculty, specialty = item.faculty, item.specialty
        group = groups.setdefault(faculty.pk, {
            "code": faculty.abbreviation, "name": faculty.name, "specialties": {},
        })
        direction = group["specialties"].setdefault(specialty.pk, {
            "code": specialty.code, "name": specialty.name,
            "quota_id": f"specialty:{faculty.quota_code or faculty.abbreviation}:{specialty.code}", "profiles": [],
        })
        direction["profiles"].append({**_profile(item), "quota_id": f"profile:{item.pk}"})
    return [{**group, "specialties": list(group["specialties"].values())} for group in groups.values()]


def specialty_profiles():
    return {
        specialty["quota_id"]: {item["id"] for item in specialty["profiles"]}
        for faculty in faculties_with_specialties()
        for specialty in faculty["specialties"]
    }


def allocation_ids():
    groups = specialty_profiles()
    return set(groups) | {f"profile:{pk}" for ids in groups.values() for pk in ids}


def profile_prompt():
    rows = ["# Справочник профилей"]
    for item in EducationalProgram.objects.order_by("id"):
        rows.append(f"## {item.pk} {item.name}\n\n{item.description}")
    return "\n\n".join(rows)
