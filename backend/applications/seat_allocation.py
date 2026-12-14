from hashlib import sha256

from .profile_catalog import PROFILE_IDS, faculties_with_specialties


SPECIALTY_PROFILES = {
    specialty["quota_id"]: {profile["id"] for profile in specialty["profiles"]}
    for faculty in faculties_with_specialties()
    for specialty in faculty["specialties"]
}


def split_seats(seats, profiles, seed):
    ordered = sorted(profiles, key=lambda profile: sha256(f"{seed}:{profile}".encode()).digest())
    share, remainder = divmod(seats, len(ordered))
    return {profile: share + (index < remainder) for index, profile in enumerate(ordered)
            if share or index < remainder}


def quota_counts(quotas):
    counts, errors = {}, {}
    for key, value in quotas.items():
        raw = str(value)
        if not raw.isascii() or not raw.isdecimal() or int(raw) > 2**31 - 1:
            errors[key] = "Укажите целое неотрицательное число мест."
        elif int(raw):
            counts[key] = int(raw)
    return counts, errors


def allocation_state(application_id, quotas):
    counts, errors = quota_counts(quotas)
    direct = {profile: counts[f"profile:{profile}"] for profile in PROFILE_IDS if f"profile:{profile}" in counts}
    totals = direct.copy()
    available = PROFILE_IDS - direct.keys()

    def allocate(key, eligible):
        if eligible:
            totals.update(split_seats(counts[key], eligible, f"{application_id}:{key}"))
        else:
            errors[key] = "Нет профилей, которым можно выделить эти места."

    for key, profiles in SPECIALTY_PROFILES.items():
        if key in counts:
            allocate(key, profiles - direct.keys())
            available -= profiles
    if "any" in counts:
        allocate("any", available)

    return {"profile_seats": totals, "errors": errors}


def reserve_size(seats):
    return min(seats - 1, max(1, (seats + 5) // 10)) if seats > 1 else 0


def allocation_plan(application_id, seats, primary, catalog_ids):
    reserve = reserve_size(seats)
    available = set(catalog_ids) - primary.keys()
    if reserve and available:
        extra = split_seats(reserve, available, f"{application_id}:reserve")
    elif reserve:
        primary_total = seats - reserve
        extra = {profile: reserve * count // primary_total for profile, count in primary.items()}
        remainder = reserve - sum(extra.values())
        ranked = sorted(primary, key=lambda profile: (-(reserve * primary[profile] % primary_total), profile))
        for profile in ranked[:remainder]:
            extra[profile] += 1
    else:
        extra = {}
    return [
        {"profile_id": profile, "seats": primary.get(profile, 0) + extra.get(profile, 0),
         "reserve_seats": extra.get(profile, 0)}
        for profile in sorted(primary.keys() | extra.keys())
    ]
