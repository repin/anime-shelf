"""Настройки приложения.

Значения можно переопределить переменными окружения, не меняя код.
"""

from __future__ import annotations

import os
from pathlib import Path

# Корень проекта: .../anime-list
BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
INDEX_FILE = STATIC_DIR / "index.html"


def _path_from_env(name: str, default: Path) -> Path:
    raw_value = os.getenv(name, "").strip()
    return Path(raw_value).expanduser().resolve() if raw_value else default


# Все пользовательские данные лежат в одной папке — её удобно копировать для бэкапа.
DATA_DIR = _path_from_env("ANIME_DATA_DIR", BASE_DIR / "data")
DB_PATH = DATA_DIR / "anime.db"
POSTERS_DIR = DATA_DIR / "posters"

# Основная папка для обложек. Если на сетевом диске она недоступна для записи,
# обложка сохраняется в DATA_DIR рядом с базой. Обе папки входят в data/.
POSTER_STORAGE_DIRS: tuple[Path, ...] = (POSTERS_DIR, DATA_DIR)

SHIKIMORI_GRAPHQL_URL = os.getenv(
    "SHIKIMORI_GRAPHQL_URL", "https://shikimori.io/api/graphql"
).strip()

# Резервное зеркало Shiki RIP. Используется только когда основной Shikimori
# недоступен. Пустое значение отключает резерв.
SHIKIMORI_FALLBACK_GRAPHQL_URL = os.getenv(
    "SHIKIMORI_FALLBACK_GRAPHQL_URL",
    "https://sakura.shikimori.site/api/graphql",
).strip()

# Shikimori просит указывать в User-Agent название приложения.
SHIKIMORI_USER_AGENT = os.getenv(
    "SHIKIMORI_USER_AGENT",
    "AnimeShelf/1.0 (local personal anime collection)",
).strip()

HOST = os.getenv("HOST", "127.0.0.1").strip()
PORT = int(os.getenv("PORT", "8000"))
OPEN_BROWSER = os.getenv("NO_BROWSER", "").strip().lower() not in {
    "1",
    "true",
    "yes",
    "on",
}

SEARCH_LIMIT = 12
CACHE_SEARCH_LIMIT = 20
MAX_NOTE_LENGTH = 2000
MAX_TAG_LENGTH = 40
MAX_TEMPLATE_NAME_LENGTH = 60
MAX_POSTER_BYTES = 20 * 1024 * 1024

# Аниме, отмеченные при добавлении как «Просмотрено давно», получают эту дату.
# Она ставит их в конец списка, который отсортирован по added_at DESC.
OLD_WATCHED_DATE = "2025-01-01T00:00:00+00:00"

# (таймаут соединения, таймаут чтения) в секундах
API_TIMEOUT = (5, 20)
POSTER_TIMEOUT = (5, 30)
