from .models import ProjectType, ProjectTheme, ProjectLocation


FILTERS = [
    {"field": "type", "name": "Тип", "model": ProjectType},
    {"field": "theme", "name": "Тематика", "model": ProjectTheme},
    {"field": "location", "name": "Локация", "model": ProjectLocation},
]