"""Бизнес-логика: поиск, добавление, заметки, удаление и экспорт."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import config, db, shikimori
from .schemas import (
    AnimeOut,
    SearchResponse,
    SearchResultOut,
    TagOut,
    TagTemplateOut,
)
from .shikimori import (
    AnimeMetadata,
    PosterDownloadError,
    PosterStorageError,
    ShikimoriError,
    ShikimoriNotFound,
    clean_description,
)

logger = logging.getLogger(__name__)


class ServiceError(Exception):
    """Ошибка с HTTP-статусом и понятным пользователю текстом."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _title_for(cache_like: dict[str, Any]) -> str:
    return (
        cache_like.get("title_ru")
        or cache_like.get("title_original")
        or cache_like.get("title_english")
        or "Без названия"
    )


def _usable_poster_file(file_name: str | None) -> str | None:
    if not file_name or Path(file_name).name != file_name:
        return None
    for directory in config.POSTER_STORAGE_DIRS:
        if (directory / file_name).is_file():
            return file_name
    return None


def _shikimori_sources() -> list[tuple[str, str]]:
    """Официальный Shikimori, затем резервное зеркало (если оно задано)."""
    sources = [("shikimori", config.SHIKIMORI_GRAPHQL_URL)]
    fallback = config.SHIKIMORI_FALLBACK_GRAPHQL_URL
    if fallback and fallback != config.SHIKIMORI_GRAPHQL_URL:
        sources.append(("mirror", fallback))
    return sources


def _fetch_remote_anime(
    shikimori_id: str,
) -> tuple[AnimeMetadata | None, ShikimoriError | None]:
    """Загружает метаданные с Shikimori; при недоступности пробует зеркало."""
    last_error: ShikimoriError | None = None

    for source, endpoint in _shikimori_sources():
        try:
            metadata = shikimori.fetch_anime(shikimori_id, endpoint=endpoint)
        except ShikimoriNotFound as exc:
            # Официальный Shikimori ответил, что такого id нет. Зеркало не
            # должно подменять этот ответ; локальный кэш всё ещё может помочь.
            return None, exc
        except ShikimoriError as exc:
            last_error = exc
            if source == "shikimori":
                logger.warning(
                    "Не удалось обновить метаданные %s на Shikimori (%s).",
                    shikimori_id,
                    exc,
                )
            else:
                logger.warning(
                    "Не удалось обновить метаданные %s на резервном зеркале (%s).",
                    shikimori_id,
                    exc,
                )
            continue

        if source == "mirror":
            logger.warning(
                "Shikimori недоступен. Метаданные %s получены через резервное зеркало.",
                shikimori_id,
            )
        return metadata, None

    return None, last_error


def _entry_to_out(entry: dict[str, Any]) -> AnimeOut:
    poster_file = _usable_poster_file(entry.get("poster_file"))
    return AnimeOut(
        id=entry["id"],
        shikimori_id=entry["shikimori_id"],
        title=_title_for(entry),
        title_ru=entry.get("title_ru"),
        title_original=entry.get("title_original") or "",
        title_english=entry.get("title_english"),
        description=clean_description(entry.get("description")),
        genres=entry.get("genres") or [],
        year=entry.get("year"),
        score=entry.get("score"),
        episodes=entry.get("episodes"),
        kind=entry.get("kind"),
        status=entry.get("status"),
        shikimori_url=entry.get("shikimori_url"),
        poster_url=f"/media/posters/{poster_file}" if poster_file else None,
        note=entry.get("note") or "",
        my_rating=entry.get("my_rating"),
        my_tags=[TagOut(**tag) for tag in (entry.get("my_tags") or [])],
        added_at=entry["added_at"],
        updated_at=entry["updated_at"],
    )


def _metadata_to_search_result(
    metadata: AnimeMetadata, in_list: bool
) -> SearchResultOut:
    return SearchResultOut(
        shikimori_id=metadata.shikimori_id,
        title=_title_for(
            {
                "title_ru": metadata.title_ru,
                "title_original": metadata.title_original,
                "title_english": metadata.title_english,
            }
        ),
        title_ru=metadata.title_ru,
        title_original=metadata.title_original,
        title_english=metadata.title_english,
        description=clean_description(metadata.description),
        genres=metadata.genres,
        year=metadata.year,
        score=metadata.score,
        episodes=metadata.episodes,
        kind=metadata.kind,
        status=metadata.status,
        in_list=in_list,
    )


def _cache_to_search_result(
    cache: dict[str, Any], in_list: bool
) -> SearchResultOut:
    return SearchResultOut(
        shikimori_id=cache["shikimori_id"],
        title=_title_for(cache),
        title_ru=cache.get("title_ru"),
        title_original=cache.get("title_original") or "",
        title_english=cache.get("title_english"),
        description=clean_description(cache.get("description")),
        genres=cache.get("genres") or [],
        year=cache.get("year"),
        score=cache.get("score"),
        episodes=cache.get("episodes"),
        kind=cache.get("kind"),
        status=cache.get("status"),
        in_list=in_list,
    )


def list_animes() -> list[AnimeOut]:
    return [_entry_to_out(entry) for entry in db.list_entries()]


def _search_in_cache(query: str) -> list[SearchResultOut]:
    normalized = query.casefold()
    rows = db.search_cache_rows(query)
    in_list = db.list_entry_ids()

    def rank(row: dict[str, Any]) -> tuple[int, int, int, str]:
        titles = [
            str(value).casefold()
            for value in (
                row.get("title_ru"),
                row.get("title_original"),
                row.get("title_english"),
                *(row.get("synonyms") or []),
            )
            if value
        ]
        exact = any(title == normalized for title in titles)
        starts = any(title.startswith(normalized) for title in titles)
        return (
            0 if exact else 1,
            0 if starts else 1,
            0 if row["shikimori_id"] in in_list else 1,
            _title_for(row).casefold(),
        )

    rows.sort(key=rank)
    return [
        _cache_to_search_result(row, row["shikimori_id"] in in_list)
        for row in rows[: config.CACHE_SEARCH_LIMIT]
    ]


def search_anime(query: str) -> SearchResponse:
    """Ищет на Shikimori; при недоступности — на зеркале, затем в кэше."""
    query = query.strip()
    if len(query) < 2:
        raise ServiceError(422, "Введите хотя бы 2 символа для поиска.")

    metadata_list: list[AnimeMetadata] | None = None
    source = "cache"
    sources = _shikimori_sources()

    for source_name, endpoint in sources:
        try:
            metadata_list = shikimori.search_anime(
                query, config.SEARCH_LIMIT, endpoint=endpoint
            )
            source = source_name
            break
        except ShikimoriError as exc:
            if source_name == "shikimori":
                logger.warning("Поиск на Shikimori не удался (%s).", exc)
            else:
                logger.warning("Поиск на резервном зеркале не удался (%s).", exc)

    if metadata_list is None:
        logger.warning("Онлайн-поиск недоступен. Использую локальный кэш.")
        results = _search_in_cache(query)
        online_label = (
            "Shikimori и резервное зеркало сейчас недоступны"
            if len(sources) > 1
            else "Shikimori сейчас недоступен"
        )
        if results:
            warning = (
                f"{online_label} — показаны совпадения из локального кэша."
            )
        else:
            warning = (
                f"{online_label}, а в локальном кэше ничего не нашлось. "
                "Уже добавленные аниме остаются доступны."
            )
        return SearchResponse(
            query=query, source="cache", results=results, warning=warning
        )

    warning: str | None = None
    if source == "mirror":
        fallback_host = urlsplit(config.SHIKIMORI_FALLBACK_GRAPHQL_URL).netloc
        if not fallback_host:
            fallback_host = config.SHIKIMORI_FALLBACK_GRAPHQL_URL
        logger.warning("Поиск выполнен через резервное зеркало %s.", fallback_host)
        warning = (
            "Shikimori сейчас недоступен — поиск выполнен через резервное "
            f"зеркало {fallback_host}."
        )

    for metadata in metadata_list:
        # Результаты поиска сразу попадают в кэш: даже если Shikimori
        # пропадёт, метаданные уже найденного аниме останутся локально.
        db.save_cache(metadata)

    in_list = db.list_entry_ids()
    results = [
        _metadata_to_search_result(metadata, metadata.shikimori_id in in_list)
        for metadata in metadata_list
    ]
    return SearchResponse(
        query=query, source=source, results=results, warning=warning
    )


def _download_poster_or_raise(shikimori_id: str, poster_urls: list[str]) -> str:
    try:
        return shikimori.download_poster(shikimori_id, poster_urls)
    except PosterStorageError as exc:
        logger.warning("Не удалось сохранить обложку %s: %s", shikimori_id, exc)
        raise ServiceError(
            503,
            f"{exc} Проверьте права на запись в папку data и свободное место на диске.",
        ) from exc
    except PosterDownloadError as exc:
        logger.warning("Не удалось скачать обложку %s: %s", shikimori_id, exc)
        raise ServiceError(
            503,
            "Не удалось скачать обложку с Shikimori или резервного зеркала. "
            "Проверьте подключение и попробуйте ещё раз.",
        ) from exc


def add_anime(shikimori_id: str, watched_long_ago: bool = False) -> AnimeOut:
    """Добавляет аниме в список, скачивая обложку и свежие метаданные."""
    shikimori_id = shikimori_id.strip()

    if db.get_entry_by_shikimori_id(shikimori_id) is not None:
        raise ServiceError(409, "Это аниме уже есть в списке.")

    cache_before = db.get_cache(shikimori_id)
    remote, fetch_error = _fetch_remote_anime(shikimori_id)

    if remote is not None:
        # Сначала обновляем кэш метаданных. Обложку не трогаем до успешной загрузки.
        db.save_cache(remote)

        poster_file = _usable_poster_file(
            cache_before.get("poster_file") if cache_before else None
        )
        if poster_file is None and remote.poster_urls:
            poster_file = _download_poster_or_raise(
                shikimori_id, remote.poster_urls
            )
            db.update_cache_poster(shikimori_id, poster_file)
        # Если у аниме на Shikimori вообще нет постера, добавляем без обложки.
    else:
        # Shikimori недоступен: работаем только с тем, что уже лежит локально.
        if cache_before is None:
            if isinstance(fetch_error, ShikimoriNotFound):
                raise ServiceError(404, "Аниме не найдено на Shikimori.")
            raise ServiceError(
                503,
                "Shikimori недоступен, а этого аниме ещё нет в локальном кэше. "
                "Попробуйте добавить его позже.",
            )

        poster_file = _usable_poster_file(cache_before.get("poster_file"))
        if poster_file is None and cache_before.get("poster_remote_url"):
            poster_file = _download_poster_or_raise(
                shikimori_id, [str(cache_before["poster_remote_url"])]
            )
            db.update_cache_poster(shikimori_id, poster_file)

    try:
        entry = db.add_entry(shikimori_id, watched_long_ago=watched_long_ago)
    except sqlite3.IntegrityError as exc:
        raise ServiceError(409, "Это аниме уже есть в списке.") from exc

    return _entry_to_out(entry)


def update_note(entry_id: int, note: str) -> AnimeOut:
    clean_note = note.strip()
    if len(clean_note) > config.MAX_NOTE_LENGTH:
        raise ServiceError(
            422, f"Заметка не должна быть длиннее {config.MAX_NOTE_LENGTH} символов."
        )

    entry = db.update_entry_note(entry_id, clean_note)
    if entry is None:
        raise ServiceError(404, "Запись не найдена.")
    return _entry_to_out(entry)


def _clean_label(value: str, max_length: int, label: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ServiceError(422, f"Поле «{label}» не может быть пустым.")
    if len(cleaned) > max_length:
        raise ServiceError(
            422, f"Поле «{label}» не должно быть длиннее {max_length} символов."
        )
    return cleaned


def update_rating(entry_id: int, my_rating: int | None) -> AnimeOut:
    if my_rating is not None and not 1 <= my_rating <= 10:
        raise ServiceError(422, "Личная оценка должна быть от 1 до 10.")

    entry = db.update_entry_rating(entry_id, my_rating)
    if entry is None:
        raise ServiceError(404, "Запись не найдена.")
    return _entry_to_out(entry)


def add_tag(entry_id: int, name: str) -> AnimeOut:
    clean_name = _clean_label(name, config.MAX_TAG_LENGTH, "Тег")
    entry = db.add_tag_to_entry(entry_id, clean_name, clean_name.casefold())
    if entry is None:
        raise ServiceError(404, "Запись не найдена.")
    return _entry_to_out(entry)


def remove_tag(entry_id: int, tag_id: int) -> AnimeOut:
    entry = db.remove_tag_from_entry(entry_id, tag_id)
    if entry is None:
        raise ServiceError(404, "Запись не найдена.")
    return _entry_to_out(entry)


def apply_template(entry_id: int, template_id: int) -> AnimeOut:
    if db.get_template(template_id) is None:
        raise ServiceError(404, "Шаблон не найден.")

    entry = db.apply_template_to_entry(entry_id, template_id)
    if entry is None:
        raise ServiceError(404, "Запись не найдена.")
    return _entry_to_out(entry)


def _template_to_out(template: dict[str, Any]) -> TagTemplateOut:
    return TagTemplateOut(
        id=template["id"],
        name=template["name"],
        tags=[TagOut(**tag) for tag in template.get("tags", [])],
    )


def list_tags() -> list[TagOut]:
    return [TagOut(**tag) for tag in db.list_tags()]


def list_templates() -> list[TagTemplateOut]:
    return [_template_to_out(template) for template in db.list_templates()]


def _validate_template(
    name: str, tag_ids: list[int]
) -> tuple[str, str, list[int]]:
    clean_name = _clean_label(
        name, config.MAX_TEMPLATE_NAME_LENGTH, "Название шаблона"
    )
    unique_tag_ids = list(dict.fromkeys(tag_ids))
    if not unique_tag_ids:
        raise ServiceError(422, "Выберите хотя бы один тег для шаблона.")

    existing = db.existing_tag_ids(unique_tag_ids)
    if len(existing) != len(unique_tag_ids):
        raise ServiceError(422, "Один или несколько тегов не найдены.")
    return clean_name, clean_name.casefold(), unique_tag_ids


def create_template(name: str, tag_ids: list[int]) -> TagTemplateOut:
    clean_name, name_key, unique_tag_ids = _validate_template(name, tag_ids)
    if db.template_name_taken(name_key):
        raise ServiceError(409, "Шаблон с таким названием уже существует.")

    try:
        template = db.create_template(clean_name, name_key, unique_tag_ids)
    except sqlite3.IntegrityError as exc:
        raise ServiceError(409, "Шаблон с таким названием уже существует.") from exc
    return _template_to_out(template)


def update_template(
    template_id: int, name: str, tag_ids: list[int]
) -> TagTemplateOut:
    if db.get_template(template_id) is None:
        raise ServiceError(404, "Шаблон не найден.")

    clean_name, name_key, unique_tag_ids = _validate_template(name, tag_ids)
    if db.template_name_taken(name_key, exclude_id=template_id):
        raise ServiceError(409, "Шаблон с таким названием уже существует.")

    try:
        template = db.update_template(
            template_id, clean_name, name_key, unique_tag_ids
        )
    except sqlite3.IntegrityError as exc:
        raise ServiceError(409, "Шаблон с таким названием уже существует.") from exc
    if template is None:
        raise ServiceError(404, "Шаблон не найден.")
    return _template_to_out(template)


def delete_template(template_id: int) -> None:
    if not db.delete_template(template_id):
        raise ServiceError(404, "Шаблон не найден.")


def delete_anime(entry_id: int) -> None:
    """Удаляет запись из списка. Кэш и обложка остаются для повторного добавления."""
    if not db.delete_entry(entry_id):
        raise ServiceError(404, "Запись не найдена.")


def export_data() -> dict[str, Any]:
    """Готовит JSON-резервную копию списка (без бинарных файлов обложек)."""
    entries = db.list_entries()
    animes: list[dict[str, Any]] = []
    for entry in entries:
        poster_file = _usable_poster_file(entry.get("poster_file"))
        animes.append(
            {
                "shikimori_id": entry["shikimori_id"],
                "title": _title_for(entry),
                "title_ru": entry.get("title_ru"),
                "title_original": entry.get("title_original"),
                "title_english": entry.get("title_english"),
                "description": clean_description(entry.get("description")),
                "note": entry.get("note") or "",
                "my_rating": entry.get("my_rating"),
                "my_tags": [tag["name"] for tag in entry.get("my_tags") or []],
                "genres": entry.get("genres") or [],
                "year": entry.get("year"),
                "score": entry.get("score"),
                "episodes": entry.get("episodes"),
                "kind": entry.get("kind"),
                "status": entry.get("status"),
                "shikimori_url": entry.get("shikimori_url"),
                "poster_file": poster_file,
                "poster_remote_url": entry.get("poster_remote_url"),
                "added_at": entry["added_at"],
                "updated_at": entry["updated_at"],
            }
        )

    return {
        "format": "anime-shelf-export",
        "version": 2,
        "exported_at": db.utc_now_iso(),
        "count": len(animes),
        "animes": animes,
        "tag_templates": [
            {
                "name": template["name"],
                "tags": [tag["name"] for tag in template["tags"]],
            }
            for template in db.list_templates()
        ],
    }
