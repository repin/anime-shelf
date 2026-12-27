"""SQLite-хранилище списка, кэша и личных данных пользователя.

Таблицы:
* anime_cache  — метаданные Shikimori и имя локального файла обложки;
* anime_entries — список пользователя: заметка, личная оценка, дата;
* tags, entry_tags — личная библиотека тегов и связи с аниме;
* tag_templates, tag_template_tags — шаблоны тегов.

Личные рейтинг и теги не записываются в anime_cache и не смешиваются
с оценкой и жанрами Shikimori.

Запись списка ссылается на кэш, поэтому удаление из списка не удаляет
метаданные и обложку. Это позволяет добавить аниме снова даже без интернета.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from . import config
from .shikimori import AnimeMetadata

_SCHEMA = """
CREATE TABLE IF NOT EXISTS anime_cache (
    shikimori_id      TEXT PRIMARY KEY,
    title_ru          TEXT,
    title_original    TEXT NOT NULL DEFAULT '',
    title_english     TEXT,
    description       TEXT,
    genres_json       TEXT NOT NULL DEFAULT '[]',
    synonyms_json     TEXT NOT NULL DEFAULT '[]',
    search_blob       TEXT NOT NULL DEFAULT '',
    year              INTEGER,
    score             REAL,
    episodes          INTEGER,
    kind              TEXT,
    status            TEXT,
    shikimori_url     TEXT,
    poster_remote_url TEXT,
    poster_file       TEXT,
    fetched_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS anime_entries (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    shikimori_id  TEXT NOT NULL UNIQUE,
    note          TEXT NOT NULL DEFAULT '',
    added_at      TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    my_rating     INTEGER,
    FOREIGN KEY (shikimori_id) REFERENCES anime_cache (shikimori_id)
);

CREATE TABLE IF NOT EXISTS tags (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    name_key   TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entry_tags (
    entry_id INTEGER NOT NULL,
    tag_id   INTEGER NOT NULL,
    PRIMARY KEY (entry_id, tag_id),
    FOREIGN KEY (entry_id) REFERENCES anime_entries (id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id) REFERENCES tags (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tag_templates (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    name_key   TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tag_template_tags (
    template_id INTEGER NOT NULL,
    tag_id      INTEGER NOT NULL,
    PRIMARY KEY (template_id, tag_id),
    FOREIGN KEY (template_id) REFERENCES tag_templates (id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id) REFERENCES tags (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_entries_added_at
    ON anime_entries (added_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_entry_tags_tag
    ON entry_tags (tag_id);
CREATE INDEX IF NOT EXISTS idx_template_tags_tag
    ON tag_template_tags (tag_id);
"""

_ENTRY_SELECT = """
SELECT
    e.id                AS entry_id,
    e.note              AS note,
    e.my_rating         AS my_rating,
    e.added_at          AS added_at,
    e.updated_at        AS entry_updated_at,
    c.shikimori_id      AS shikimori_id,
    c.title_ru          AS title_ru,
    c.title_original    AS title_original,
    c.title_english     AS title_english,
    c.description       AS description,
    c.genres_json       AS genres_json,
    c.synonyms_json     AS synonyms_json,
    c.year              AS year,
    c.score             AS score,
    c.episodes          AS episodes,
    c.kind              AS kind,
    c.status            AS status,
    c.shikimori_url     AS shikimori_url,
    c.poster_remote_url AS poster_remote_url,
    c.poster_file       AS poster_file,
    c.fetched_at        AS fetched_at
FROM anime_entries AS e
JOIN anime_cache AS c ON c.shikimori_id = e.shikimori_id
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json_list(raw_value: Any) -> list[str]:
    try:
        value = json.loads(raw_value or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if item]


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    """Отдельное соединение на операцию: так проще и безопаснее для SQLite."""
    connection = sqlite3.connect(config.DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    """Создаёт папки и таблицы. Можно вызывать при каждом запуске."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.POSTERS_DIR.mkdir(parents=True, exist_ok=True)
    with get_conn() as connection:
        connection.executescript(_SCHEMA)

        # Мягкая миграция старых баз: CREATE TABLE IF NOT EXISTS не добавляет
        # новые колонки в уже существующую anime_entries.
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(anime_entries)")
        }
        if "my_rating" not in columns:
            connection.execute("ALTER TABLE anime_entries ADD COLUMN my_rating INTEGER")


def _cache_from_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["genres"] = _json_list(data.pop("genres_json", "[]"))
    data["synonyms"] = _json_list(data.pop("synonyms_json", "[]"))
    data.pop("search_blob", None)
    return data


def _entry_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["entry_id"],
        "shikimori_id": row["shikimori_id"],
        "note": row["note"],
        "my_rating": row["my_rating"],
        "added_at": row["added_at"],
        "updated_at": row["entry_updated_at"],
        "title_ru": row["title_ru"],
        "title_original": row["title_original"],
        "title_english": row["title_english"],
        "description": row["description"],
        "genres": _json_list(row["genres_json"]),
        "synonyms": _json_list(row["synonyms_json"]),
        "year": row["year"],
        "score": row["score"],
        "episodes": row["episodes"],
        "kind": row["kind"],
        "status": row["status"],
        "shikimori_url": row["shikimori_url"],
        "poster_remote_url": row["poster_remote_url"],
        "poster_file": row["poster_file"],
        "fetched_at": row["fetched_at"],
    }


def _fetch_entry(connection: sqlite3.Connection, entry_id: int) -> sqlite3.Row | None:
    return connection.execute(
        _ENTRY_SELECT + " WHERE e.id = ?", (entry_id,)
    ).fetchone()


def _tags_for_entries(
    connection: sqlite3.Connection, entry_ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    """Возвращает теги для набора записей одним запросом."""
    if not entry_ids:
        return {}

    placeholders = ", ".join("?" for _ in entry_ids)
    rows = connection.execute(
        f"""
        SELECT et.entry_id AS entry_id, t.id AS id, t.name AS name
          FROM entry_tags AS et
          JOIN tags AS t ON t.id = et.tag_id
         WHERE et.entry_id IN ({placeholders})
         ORDER BY t.name_key
        """,
        tuple(entry_ids),
    ).fetchall()

    result: dict[int, list[dict[str, Any]]] = {entry_id: [] for entry_id in entry_ids}
    for row in rows:
        result[row["entry_id"]].append({"id": row["id"], "name": row["name"]})
    return result


def _attach_tags(
    connection: sqlite3.Connection, entries: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    tags_by_entry = _tags_for_entries(connection, [entry["id"] for entry in entries])
    for entry in entries:
        entry["my_tags"] = tags_by_entry.get(entry["id"], [])
    return entries


def _entry_with_tags(
    connection: sqlite3.Connection, entry_id: int
) -> dict[str, Any] | None:
    row = _fetch_entry(connection, entry_id)
    if row is None:
        return None
    entry = _entry_from_row(row)
    entry["my_tags"] = _tags_for_entries(connection, [entry_id]).get(entry_id, [])
    return entry


def save_cache(metadata: AnimeMetadata, poster_file: str | None = None) -> None:
    """Добавляет или обновляет метаданные в кэше.

    Пустые поля нового ответа не затирают уже сохранённые данные.
    poster_file передаётся только после успешного скачивания обложки.
    """
    now = utc_now_iso()
    titles = [
        metadata.title_ru,
        metadata.title_original,
        metadata.title_english,
        *metadata.synonyms,
    ]
    search_blob = " ".join(title for title in titles if title).casefold()
    poster_remote_url = metadata.poster_urls[0] if metadata.poster_urls else None
    genres_json = json.dumps(metadata.genres, ensure_ascii=False)
    synonyms_json = json.dumps(metadata.synonyms, ensure_ascii=False)

    with get_conn() as connection:
        connection.execute(
            """
            INSERT INTO anime_cache (
                shikimori_id, title_ru, title_original, title_english,
                description, genres_json, synonyms_json, search_blob,
                year, score, episodes, kind, status, shikimori_url,
                poster_remote_url, poster_file, fetched_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(shikimori_id) DO UPDATE SET
                title_ru          = COALESCE(excluded.title_ru, anime_cache.title_ru),
                title_original    = CASE
                                        WHEN excluded.title_original <> ''
                                        THEN excluded.title_original
                                        ELSE anime_cache.title_original
                                    END,
                title_english     = COALESCE(excluded.title_english, anime_cache.title_english),
                description       = COALESCE(excluded.description, anime_cache.description),
                genres_json       = CASE
                                        WHEN excluded.genres_json <> '[]'
                                        THEN excluded.genres_json
                                        ELSE anime_cache.genres_json
                                    END,
                synonyms_json     = CASE
                                        WHEN excluded.synonyms_json <> '[]'
                                        THEN excluded.synonyms_json
                                        ELSE anime_cache.synonyms_json
                                    END,
                search_blob       = excluded.search_blob,
                year              = COALESCE(excluded.year, anime_cache.year),
                score             = COALESCE(excluded.score, anime_cache.score),
                episodes          = COALESCE(excluded.episodes, anime_cache.episodes),
                kind              = COALESCE(excluded.kind, anime_cache.kind),
                status            = COALESCE(excluded.status, anime_cache.status),
                shikimori_url     = COALESCE(excluded.shikimori_url, anime_cache.shikimori_url),
                poster_remote_url = COALESCE(excluded.poster_remote_url, anime_cache.poster_remote_url),
                poster_file       = COALESCE(excluded.poster_file, anime_cache.poster_file),
                fetched_at        = excluded.fetched_at,
                updated_at        = excluded.updated_at
            """,
            (
                metadata.shikimori_id,
                metadata.title_ru,
                metadata.title_original,
                metadata.title_english,
                metadata.description,
                genres_json,
                synonyms_json,
                search_blob,
                metadata.year,
                metadata.score,
                metadata.episodes,
                metadata.kind,
                metadata.status,
                metadata.shikimori_url,
                poster_remote_url,
                poster_file,
                now,
                now,
            ),
        )


def update_cache_poster(shikimori_id: str, poster_file: str) -> None:
    with get_conn() as connection:
        connection.execute(
            """
            UPDATE anime_cache
               SET poster_file = ?, updated_at = ?
             WHERE shikimori_id = ?
            """,
            (poster_file, utc_now_iso(), shikimori_id),
        )


def get_cache(shikimori_id: str) -> dict[str, Any] | None:
    with get_conn() as connection:
        row = connection.execute(
            "SELECT * FROM anime_cache WHERE shikimori_id = ?", (shikimori_id,)
        ).fetchone()
    return _cache_from_row(row) if row else None


def search_cache_rows(query: str, limit: int = 200) -> list[dict[str, Any]]:
    """Ищет по названиям в уже загруженном кэше (без обращения к сети)."""
    normalized = query.strip().casefold()
    if not normalized:
        return []
    escaped = (
        normalized.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    )
    with get_conn() as connection:
        rows = connection.execute(
            """
            SELECT *
              FROM anime_cache
             WHERE search_blob LIKE ? ESCAPE '\\'
             ORDER BY updated_at DESC
             LIMIT ?
            """,
            (f"%{escaped}%", limit),
        ).fetchall()
    return [_cache_from_row(row) for row in rows]


def list_entry_ids() -> set[str]:
    with get_conn() as connection:
        rows = connection.execute("SELECT shikimori_id FROM anime_entries").fetchall()
    return {row["shikimori_id"] for row in rows}


def list_entries() -> list[dict[str, Any]]:
    with get_conn() as connection:
        rows = connection.execute(
            _ENTRY_SELECT + " ORDER BY e.added_at DESC, e.id DESC"
        ).fetchall()
        entries = [_entry_from_row(row) for row in rows]
        _attach_tags(connection, entries)
    return entries


def get_entry(entry_id: int) -> dict[str, Any] | None:
    with get_conn() as connection:
        return _entry_with_tags(connection, entry_id)


def get_entry_by_shikimori_id(shikimori_id: str) -> dict[str, Any] | None:
    with get_conn() as connection:
        row = connection.execute(
            _ENTRY_SELECT + " WHERE e.shikimori_id = ?", (shikimori_id,)
        ).fetchone()
        if row is None:
            return None
        entry = _entry_from_row(row)
        entry["my_tags"] = _tags_for_entries(connection, [entry["id"]]).get(entry["id"], [])
        return entry


def add_entry(
    shikimori_id: str, note: str = "", watched_long_ago: bool = False
) -> dict[str, Any]:
    """Добавляет запись. Для старых просмотров дата принудительно 01.01.2025."""
    now = utc_now_iso()
    added_at = config.OLD_WATCHED_DATE if watched_long_ago else now
    with get_conn() as connection:
        cursor = connection.execute(
            """
            INSERT INTO anime_entries (shikimori_id, note, added_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (shikimori_id, note, added_at, now),
        )
        entry_id = int(cursor.lastrowid)
        entry = _entry_with_tags(connection, entry_id)
    if entry is None:  # pragma: no cover - защита от неожиданного состояния БД
        raise RuntimeError("Не удалось прочитать только что созданную запись.")
    return entry


def update_entry_note(entry_id: int, note: str) -> dict[str, Any] | None:
    with get_conn() as connection:
        cursor = connection.execute(
            "UPDATE anime_entries SET note = ?, updated_at = ? WHERE id = ?",
            (note, utc_now_iso(), entry_id),
        )
        if cursor.rowcount == 0:
            return None
        return _entry_with_tags(connection, entry_id)


def delete_entry(entry_id: int) -> bool:
    with get_conn() as connection:
        cursor = connection.execute(
            "DELETE FROM anime_entries WHERE id = ?", (entry_id,)
        )
        return cursor.rowcount > 0


def update_entry_rating(entry_id: int, rating: int | None) -> dict[str, Any] | None:
    with get_conn() as connection:
        cursor = connection.execute(
            "UPDATE anime_entries SET my_rating = ?, updated_at = ? WHERE id = ?",
            (rating, utc_now_iso(), entry_id),
        )
        if cursor.rowcount == 0:
            return None
        return _entry_with_tags(connection, entry_id)


def list_tags() -> list[dict[str, Any]]:
    with get_conn() as connection:
        rows = connection.execute(
            "SELECT id, name FROM tags ORDER BY name_key"
        ).fetchall()
    return [{"id": row["id"], "name": row["name"]} for row in rows]


def existing_tag_ids(tag_ids: list[int]) -> set[int]:
    ids = sorted(set(tag_ids))
    if not ids:
        return set()
    placeholders = ", ".join("?" for _ in ids)
    with get_conn() as connection:
        rows = connection.execute(
            f"SELECT id FROM tags WHERE id IN ({placeholders})", tuple(ids)
        ).fetchall()
    return {int(row["id"]) for row in rows}


def add_tag_to_entry(
    entry_id: int, name: str, name_key: str
) -> dict[str, Any] | None:
    now = utc_now_iso()
    with get_conn() as connection:
        if connection.execute(
            "SELECT 1 FROM anime_entries WHERE id = ?", (entry_id,)
        ).fetchone() is None:
            return None

        row = connection.execute(
            "SELECT id FROM tags WHERE name_key = ?", (name_key,)
        ).fetchone()
        if row is None:
            cursor = connection.execute(
                "INSERT INTO tags (name, name_key, created_at) VALUES (?, ?, ?)",
                (name, name_key, now),
            )
            tag_id = int(cursor.lastrowid)
        else:
            tag_id = int(row["id"])

        connection.execute(
            "INSERT OR IGNORE INTO entry_tags (entry_id, tag_id) VALUES (?, ?)",
            (entry_id, tag_id),
        )
        connection.execute(
            "UPDATE anime_entries SET updated_at = ? WHERE id = ?",
            (now, entry_id),
        )
        return _entry_with_tags(connection, entry_id)


def remove_tag_from_entry(
    entry_id: int, tag_id: int
) -> dict[str, Any] | None:
    with get_conn() as connection:
        if connection.execute(
            "SELECT 1 FROM anime_entries WHERE id = ?", (entry_id,)
        ).fetchone() is None:
            return None

        connection.execute(
            "DELETE FROM entry_tags WHERE entry_id = ? AND tag_id = ?",
            (entry_id, tag_id),
        )
        connection.execute(
            "UPDATE anime_entries SET updated_at = ? WHERE id = ?",
            (utc_now_iso(), entry_id),
        )
        return _entry_with_tags(connection, entry_id)


def apply_template_to_entry(
    entry_id: int, template_id: int
) -> dict[str, Any] | None:
    with get_conn() as connection:
        if connection.execute(
            "SELECT 1 FROM anime_entries WHERE id = ?", (entry_id,)
        ).fetchone() is None:
            return None
        if connection.execute(
            "SELECT 1 FROM tag_templates WHERE id = ?", (template_id,)
        ).fetchone() is None:
            return None

        connection.execute(
            """
            INSERT OR IGNORE INTO entry_tags (entry_id, tag_id)
            SELECT ?, tag_id
              FROM tag_template_tags
             WHERE template_id = ?
            """,
            (entry_id, template_id),
        )
        connection.execute(
            "UPDATE anime_entries SET updated_at = ? WHERE id = ?",
            (utc_now_iso(), entry_id),
        )
        return _entry_with_tags(connection, entry_id)


def _template_tags_map(
    connection: sqlite3.Connection,
) -> dict[int, list[dict[str, Any]]]:
    rows = connection.execute(
        """
        SELECT ttt.template_id AS template_id, t.id AS id, t.name AS name
          FROM tag_template_tags AS ttt
          JOIN tags AS t ON t.id = ttt.tag_id
         ORDER BY t.name_key
        """
    ).fetchall()
    result: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        result.setdefault(row["template_id"], []).append(
            {"id": row["id"], "name": row["name"]}
        )
    return result


def _template_dict(
    row: sqlite3.Row, tags_by_template: dict[int, list[dict[str, Any]]]
) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "tags": tags_by_template.get(row["id"], []),
    }


def list_templates() -> list[dict[str, Any]]:
    with get_conn() as connection:
        rows = connection.execute(
            "SELECT id, name FROM tag_templates ORDER BY name_key"
        ).fetchall()
        tags_by_template = _template_tags_map(connection)
    return [_template_dict(row, tags_by_template) for row in rows]


def _fetch_template(
    connection: sqlite3.Connection, template_id: int
) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT id, name FROM tag_templates WHERE id = ?", (template_id,)
    ).fetchone()
    if row is None:
        return None
    return _template_dict(row, _template_tags_map(connection))


def get_template(template_id: int) -> dict[str, Any] | None:
    with get_conn() as connection:
        return _fetch_template(connection, template_id)


def template_name_taken(name_key: str, exclude_id: int | None = None) -> bool:
    with get_conn() as connection:
        if exclude_id is None:
            row = connection.execute(
                "SELECT 1 FROM tag_templates WHERE name_key = ?", (name_key,)
            ).fetchone()
        else:
            row = connection.execute(
                "SELECT 1 FROM tag_templates WHERE name_key = ? AND id <> ?",
                (name_key, exclude_id),
            ).fetchone()
    return row is not None


def create_template(
    name: str, name_key: str, tag_ids: list[int]
) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as connection:
        cursor = connection.execute(
            """
            INSERT INTO tag_templates (name, name_key, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (name, name_key, now, now),
        )
        template_id = int(cursor.lastrowid)
        connection.executemany(
            "INSERT INTO tag_template_tags (template_id, tag_id) VALUES (?, ?)",
            [(template_id, tag_id) for tag_id in tag_ids],
        )
        template = _fetch_template(connection, template_id)
    if template is None:  # pragma: no cover - защита от неожиданного состояния БД
        raise RuntimeError("Не удалось прочитать только что созданный шаблон.")
    return template


def update_template(
    template_id: int, name: str, name_key: str, tag_ids: list[int]
) -> dict[str, Any] | None:
    with get_conn() as connection:
        cursor = connection.execute(
            """
            UPDATE tag_templates
               SET name = ?, name_key = ?, updated_at = ?
             WHERE id = ?
            """,
            (name, name_key, utc_now_iso(), template_id),
        )
        if cursor.rowcount == 0:
            return None
        connection.execute(
            "DELETE FROM tag_template_tags WHERE template_id = ?", (template_id,)
        )
        connection.executemany(
            "INSERT INTO tag_template_tags (template_id, tag_id) VALUES (?, ?)",
            [(template_id, tag_id) for tag_id in tag_ids],
        )
        return _fetch_template(connection, template_id)


def delete_template(template_id: int) -> bool:
    with get_conn() as connection:
        cursor = connection.execute(
            "DELETE FROM tag_templates WHERE id = ?", (template_id,)
        )
        return cursor.rowcount > 0
