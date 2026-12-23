import json
import re
from html.parser import HTMLParser
from urllib.request import Request, urlopen

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.text import slugify

from users.models import Specialty
from showcase.models import Project, ProjectTheme


PRODUCTS_BASE_URL = (
    "https://store.tildaapi.com/api/getproductslist/"
    "?storepartuid=929552140781"
    "&recid=413315123"
    "&c=1798039801739"
    "&getparts=true&getoptions=true"
    "&flag_root=withroot"
)

FILTERS_URL = (
    "https://store.tildaapi.com/api/getfilters/"
    "?storepartuid=929552140781"
    "&c=1798039800059"
)

PAGE_SIZE = 100
MAX_PAGES = 50

DEFAULT_THEMES = [
    "IT",
    "Дизайн",
    "Мультимедиа",
    "Научные проекты",
    "Соцтех",
    "Стратегические проекты",
    "Технология",
    "Транспорт",
    "Урбанистика",
    "Химбиотех",
]

SECTION_HEADINGS = (
    r"Актуальность|Проблема|Цель|Задачи|Результат|Партн[её]ры\s+проекта"
)


def fetch_json(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def extract_products(data):
    if not isinstance(data, dict):
        return []
    products = data.get("products")
    if isinstance(products, list):
        return [p for p in products if isinstance(p, dict) and "uid" in p]
    return []


def fetch_all_products():
    all_products = []
    seen_uids = set()
    slice_num = 1

    while slice_num <= MAX_PAGES:
        url = f"{PRODUCTS_BASE_URL}&slice={slice_num}&size={PAGE_SIZE}"
        data = fetch_json(url)
        page_products = extract_products(data)

        if not page_products:
            break

        for product in page_products:
            uid = product.get("uid")
            if uid and uid not in seen_uids:
                seen_uids.add(uid)
                all_products.append(product)

        if len(page_products) < PAGE_SIZE:
            break

        slice_num += 1

    return all_products


def extract_filters_array(data):
    if not isinstance(data, dict):
        return []
    filters = data.get("filters")
    if isinstance(filters, list):
        return filters
    if isinstance(filters, dict):
        inner = filters.get("filters")
        if isinstance(inner, list):
            return inner
    return []


def extract_filter_map(data, filter_name):
    result = {}
    for f in extract_filters_array(data):
        if not isinstance(f, dict) or f.get("name") != filter_name:
            continue
        for item in f.get("values") or []:
            if not isinstance(item, dict):
                continue
            item_id = item.get("id")
            item_value = item.get("value")
            if item_id is not None and item_value:
                result[str(item_id)] = item_value
    return result


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        text = data.strip()
        if text:
            self.parts.append(text)


def html_to_text(value):
    parser = TextParser()
    parser.feed(value or "")
    return "\n".join(parser.parts)


def extract_section(text, section):
    pattern = (
        rf"(?:^|\n)[ \t]*{re.escape(section)}[ \t]*:?[ \t]*(?:\n|$)"
        rf"(.*?)"
        rf"(?=\n[ \t]*(?:{SECTION_HEADINGS})[ \t]*:?[ \t]*(?:\n|$)|\Z)"
    )
    match = re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL)
    return match.group(1).strip() if match else ""


def parse_ids(value):
    if not value:
        return []
    try:
        data = json.loads(value) if isinstance(value, str) else value
        return [str(item) for item in data]
    except (ValueError, TypeError):
        return []


def clean_text(value):
    if not value:
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    result = []
    blank_run = 0
    for line in lines:
        if line.strip():
            if blank_run >= 2:
                result.append("")
            blank_run = 0
            result.append(line)
        else:
            blank_run += 1
    return "\n".join(result).strip()


def strip_double_numbering(text):
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"^(\s*)(\d{1,2})\.\s+\2\.\s+", r"\1\2. ", text)
        text = re.sub(r"(\s)(\d{1,2})\.\s+\2\.\s+", r"\1\2. ", text)
    return text


def split_numbered_items(text):
    pattern = re.compile(r"(?:^|\s)(\d{1,2})\.\s+(?=\S)")
    matches = list(pattern.finditer(text))
    if not matches:
        return []
    items = []
    for i, match in enumerate(matches):
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        item = text[start:end].strip()
        if item:
            items.append(item)
    return items


def normalize_tasks(value):
    if not value:
        return ""
    text = value.strip()
    if not text:
        return ""
    text = strip_double_numbering(text)
    items = split_numbered_items(text)
    if not items:
        return clean_text(text)
    return "\n".join(f"{i}. {item}" for i, item in enumerate(items, 1))


def normalize_result(value):
    if not value:
        return ""
    text = value.strip()
    if not text:
        return ""
    parts = re.split(r"\s*[•·]\s*", text)
    items = [p.strip() for p in parts if p.strip()]
    if len(items) > 1:
        return "\n".join(f"• {item}" for item in items)
    return normalize_tasks(text)


def seed_themes():
    for theme_name in DEFAULT_THEMES:
        ProjectTheme.objects.get_or_create(
            name=theme_name,
            defaults={
                "slug": slugify(theme_name, allow_unicode=True) or "default",
            },
        )


def seed_specialties(filter_data):
    specialty_map = extract_filter_map(filter_data, "storepartuid")
    existing = {s.name.lower() for s in Specialty.objects.all()}
    created = 0
    for name in specialty_map.values():
        clean = name.strip()
        if not clean or clean.lower() in existing:
            continue
        Specialty.objects.create(name=clean)
        existing.add(clean.lower())
        created += 1
    return created


class Command(BaseCommand):
    help = "Seed or update projects from Tilda store export"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dedupe",
            action="store_true",
            help="Удалить дубли Project по title перед импортом",
        )

    def handle(self, *args, **options):
        if options.get("dedupe"):
            self._dedupe_projects()

        self.stdout.write("Загрузка фильтров Tilda...")
        filter_data = fetch_json(FILTERS_URL)

        with transaction.atomic():
            seed_themes()
            self.stdout.write("Тематики синхронизированы.")

            created_specialties = seed_specialties(filter_data)
            self.stdout.write(f"Создано специальностей: {created_specialties}")

        self.stdout.write("Загрузка проектов Tilda...")
        products = fetch_all_products()
        self.stdout.write(f"Получено проектов: {len(products)}")

        specialty_map = extract_filter_map(filter_data, "storepartuid")
        specialties_by_name = {
            s.name.lower(): s for s in Specialty.objects.all()
        }

        imported = 0
        skipped = 0
        errors = 0

        for item in products:
            uid = item.get("uid")
            title = (item.get("title") or "").strip()

            if not uid or not title:
                skipped += 1
                continue

            try:
                raw_text = html_to_text(item.get("text", ""))

                brand = (item.get("brand") or "Технология").strip() or "Технология"

                with transaction.atomic():
                    theme, _ = ProjectTheme.objects.get_or_create(
                        name=brand,
                        defaults={
                            "slug": slugify(brand, allow_unicode=True) or "default",
                        },
                    )

                    project = (
                        Project.objects.filter(title=title)
                        .order_by("id")
                        .first()
                    )
                    if project is None:
                        project = Project.objects.create(title=title)

                    project.short_description = clean_text(item.get("descr") or "")
                    project.relevance = clean_text(
                        extract_section(raw_text, "Актуальность")
                    )
                    project.problem = clean_text(
                        extract_section(raw_text, "Проблема")
                    )
                    project.goal = clean_text(
                        extract_section(raw_text, "Цель")
                    )
                    project.tasks = normalize_tasks(
                        extract_section(raw_text, "Задачи")
                    )
                    project.expected_result = normalize_result(
                        extract_section(raw_text, "Результат")
                    )
                    project.theme = theme
                    project.is_active = True
                    project.is_published = True
                    project.save()

                    specialty_ids = parse_ids(item.get("partuids"))
                    matched_specialties = []
                    seen_ids = set()

                    for specialty_id in specialty_ids:
                        specialty_name = specialty_map.get(specialty_id)
                        if not specialty_name:
                            continue
                        specialty = specialties_by_name.get(specialty_name.lower())
                        if specialty and specialty.pk not in seen_ids:
                            matched_specialties.append(specialty)
                            seen_ids.add(specialty.pk)

                    project.specialties.set(matched_specialties)

                imported += 1

            except Exception as exc:
                errors += 1
                self.stderr.write(f"Ошибка на проекте '{title[:60]}': {exc}")
                continue

        self.stdout.write(
            self.style.SUCCESS(
                f"Готово. Импортировано/обновлено: {imported}. "
                f"Пропущено: {skipped}. Ошибок: {errors}."
            )
        )

    def _dedupe_projects(self):
        from django.db.models import Count, Min

        self.stdout.write("Поиск дублей Project по title...")
        dupes = (
            Project.objects.values("title")
            .annotate(cnt=Count("id"), keep_id=Min("id"))
            .filter(cnt__gt=1)
        )
        to_delete = []
        for d in dupes:
            ids = list(
                Project.objects.filter(title=d["title"])
                .exclude(id=d["keep_id"])
                .values_list("id", flat=True)
            )
            to_delete.extend(ids)

        if to_delete:
            Project.objects.filter(id__in=to_delete).delete()
            self.stdout.write(
                self.style.WARNING(f"Удалено дублей Project: {len(to_delete)}")
            )
        else:
            self.stdout.write("Дублей не найдено.")