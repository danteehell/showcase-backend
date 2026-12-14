import json
from pathlib import Path


FACULTY_NAMES = {
    "ИГиИК": "Факультет графики и искусства книги имени В.А. Фаворского",
    "ИИДиЖ": "Факультет издательского дела и журналистики",
    "ПИ": "Полиграфический факультет",
    "ТФ": "Транспортный факультет",
    "ФИТ": "Факультет информационных технологий",
    "ФМ": "Факультет машиностроения",
    "ФУиГХ": "Факультет урбанистики и городского хозяйства",
    "ФХТиБ": "Факультет химической технологии и биотехнологии",
    "ФЭиУ": "Факультет экономики и управления",
}

# Specialty labels from the university quota catalog.
SPECIALTIES = {
    "01.03.02": "Прикладная математика и информатика",
    "08.03.01": "Строительство",
    "09.03.01": "Информатика и вычислительная техника",
    "09.03.02": "Информационные системы и технологии",
    "09.03.03": "Прикладная информатика",
    "10.03.01": "Информационная безопасность",
    "10.05.03": "Информационная безопасность автоматизированных систем",
    "11.03.01": "Радиотехника",
    "13.03.01": "Теплоэнергетика и теплотехника",
    "13.03.02": "Электроэнергетика и электротехника",
    "13.03.03": "Энергетическое машиностроение",
    "15.03.01": "Машиностроение",
    "15.03.02": "Технологические машины и оборудование",
    "15.03.03": "Прикладная механика",
    "15.03.04": "Автоматизация технологических процессов и производств",
    "15.03.05": "Конструкторско-технологическое обеспечение машиностроительных производств",
    "15.03.06": "Мехатроника и робототехника",
    "16.03.03": "Холодильная, криогенная техника и системы жизнеобеспечения",
    "18.03.02": "Энерго- и ресурсосберегающие процессы в химической технологии, нефтехимии и биотехнологии",
    "19.03.01": "Биотехнология",
    "20.03.01": "Техносферная безопасность",
    "22.03.01": "Материаловедение и технологии материалов",
    "23.03.02": "Наземные транспортно-технологические комплексы",
    "23.03.03": "Эксплуатация транспортно-технологических машин и комплексов",
    "23.05.01": "Наземные транспортно-технологические средства",
    "27.03.02": "Управление качеством",
    "27.03.04": "Управление в технических системах",
    "27.03.05": "Инноватика",
    "29.03.03": "Технология полиграфического и упаковочного производства",
    "29.03.04": "Технология художественной обработки материалов",
    "38.03.01": "Экономика",
    "38.03.02": "Менеджмент",
    "38.03.03": "Управление персоналом",
    "42.03.01": "Реклама и связи с общественностью",
    "42.03.02": "Журналистика",
    "42.03.03": "Издательское дело",
    "54.03.01": "Дизайн",
    "54.05.03": "Графика",
}


PROFILES = json.loads((Path(__file__).with_name("data") / "profile_catalog.json").read_text(encoding="utf-8"))
PROFILE_IDS = frozenset(profile["id"] for profile in PROFILES)


def faculties():
    groups = {
        code: {"code": code, "name": name, "profiles": []}
        for code, name in FACULTY_NAMES.items()
    }
    for profile in PROFILES:
        groups[profile["faculty"]]["profiles"].append(
            {
                "id": profile["id"],
                "code": profile["code"],
                "name": profile["name"],
                "description": profile["description"],
            }
        )
    return list(groups.values())


def faculties_with_specialties():
    catalog = faculties()
    for faculty in catalog:
        specialties = {}
        for profile in faculty.pop("profiles"):
            code = profile["code"]
            specialty = specialties.setdefault(code, {
                "code": code,
                "name": SPECIALTIES[code],
                "quota_id": f"specialty:{faculty['code']}:{code}",
                "profiles": [],
            })
            specialty["profiles"].append({**profile, "quota_id": f"profile:{profile['id']}"})
        faculty["specialties"] = list(specialties.values())
    return catalog


ALLOCATION_IDS = {
    key
    for faculty in faculties_with_specialties()
    for specialty in faculty["specialties"]
    for key in [specialty["quota_id"], *(profile["quota_id"] for profile in specialty["profiles"])]
}


def specialty_map():
    """Many faculty-specific profiles can share one administrative code."""
    from users.models import Specialty

    by_code = Specialty.objects.in_bulk({row["code"] for row in PROFILES}, field_name="code")
    return {row["id"]: by_code.get(row["code"]) for row in PROFILES}
