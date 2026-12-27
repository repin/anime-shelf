"""Клиент Shikimori GraphQL и загрузка обложек.

Все запросы к Shikimori выполняются только отсюда, на стороне бэкенда.
Браузер с Shikimori не общается.
"""

from __future__ import annotations

import hashlib
import html
import logging
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from typing import Any, Sequence
from urllib.parse import urlsplit

import requests

from . import config

logger = logging.getLogger(__name__)


class ShikimoriError(Exception):
    """Базовая ошибка обращения к Shikimori."""


class ShikimoriNotFound(ShikimoriError):
    """Аниме с указанным id не найдено."""


class PosterDownloadError(ShikimoriError):
    """Не удалось скачать или сохранить обложку."""


class PosterStorageError(PosterDownloadError):
    """Обложка скачана, но её не удалось записать в папку проекта."""


@dataclass(frozen=True)
class AnimeMetadata:
    """Нормализованные метаданные аниме, не зависящие от формата GraphQL."""

    shikimori_id: str
    title_ru: str | None
    title_original: str
    title_english: str | None
    description: str | None
    genres: list[str] = field(default_factory=list)
    synonyms: list[str] = field(default_factory=list)
    year: int | None = None
    score: float | None = None
    episodes: int | None = None
    kind: str | None = None
    status: str | None = None
    shikimori_url: str | None = None
    # В порядке предпочтения: от самого качественного постера к запасным.
    poster_urls: list[str] = field(default_factory=list)


_ANIME_FIELDS = """
    id
    name
    russian
    english
    description
    url
    kind
    status
    episodes
    score
    airedOn { year }
    releasedOn { year }
    synonyms
    genres { russian }
    poster {
        originalUrl
        mainAlt2xUrl
        main2xUrl
        mainAltUrl
        mainUrl
    }
"""

_SEARCH_QUERY = f"""
query SearchAnime($search: String!, $limit: PositiveInt!) {{
    animes(search: $search, limit: $limit) {{
        {_ANIME_FIELDS}
    }}
}}
"""

_ANIME_BY_ID_QUERY = f"""
query AnimeById($ids: String, $limit: PositiveInt!) {{
    animes(ids: $ids, limit: $limit) {{
        {_ANIME_FIELDS}
    }}
}}
"""

_POSTER_SIZE_ORDER = (
    "originalUrl",
    "mainAlt2xUrl",
    "main2xUrl",
    "mainAltUrl",
    "mainUrl",
)

def _headers(*, accept: str = "application/json") -> dict[str, str]:
    return {
        "User-Agent": config.SHIKIMORI_USER_AGENT,
        "Accept": accept,
    }


def _text_or_none(value: Any) -> str | None:
    """Приводит текст к строке, убирает пустые значения и нормализует переводы строк."""
    if value is None:
        return None
    text = str(value).replace("\r\n", "\n").replace("\r", "\n").strip()
    return text or None


_DESCRIPTION_TAG_NAMES = (
    "character",
    "anime",
    "manga",
    "ranobe",
    "person",
    "url",
    "i",
    "b",
    "u",
    "s",
    "color",
    "size",
    "quote",
    "spoiler",
    "center",
)
_DESCRIPTION_TAG_RE = re.compile(
    r"\[/?(?:" + "|".join(_DESCRIPTION_TAG_NAMES) + r")(?:=[^\]\r\n]*)?\]",
    re.IGNORECASE,
)
_DESCRIPTION_IMAGE_RE = re.compile(
    r"\[(?:img|image)(?:=[^\]\r\n]*)?\].*?\[/(?:img|image)\]",
    re.IGNORECASE | re.DOTALL,
)
_DESCRIPTION_BR_RE = re.compile(r"\[br\s*/?\]", re.IGNORECASE)


def clean_description(value: Any) -> str | None:
    """Убирает служебную разметку Shikimori, сохраняя читаемый текст."""
    text = _text_or_none(value)
    if text is None:
        return None

    text = text.replace("\xa0", " ")
    text = _DESCRIPTION_IMAGE_RE.sub("", text)
    text = _DESCRIPTION_BR_RE.sub("\n", text)
    text = _DESCRIPTION_TAG_RE.sub("", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return _text_or_none(text)


def _int_or_none(value: Any) -> int | None:
    try:
        result = int(value)
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def _score_or_none(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def _absolute_url(raw_url: Any, base_url: str | None = None) -> str | None:
    url = _text_or_none(raw_url)
    if not url:
        return None
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        parts = urlsplit(base_url or config.SHIKIMORI_GRAPHQL_URL)
        return f"{parts.scheme}://{parts.netloc}{url}"
    if url.startswith(("http://", "https://")):
        return url
    return None


def _metadata_from_node(
    node: dict[str, Any], base_url: str | None = None
) -> AnimeMetadata | None:
    raw_id = node.get("id")
    if raw_id is None:
        return None
    shikimori_id = str(raw_id).strip()
    if not shikimori_id:
        return None

    poster = node.get("poster") or {}
    poster_urls: list[str] = []
    if isinstance(poster, dict):
        for key in _POSTER_SIZE_ORDER:
            # Резервное зеркало отдаёт относительные ссылки на обложки.
            url = _absolute_url(poster.get(key), base_url)
            if url and url not in poster_urls:
                poster_urls.append(url)

    genres: list[str] = []
    for genre in node.get("genres") or []:
        if isinstance(genre, dict):
            name = _text_or_none(genre.get("russian"))
            if name and name not in genres:
                genres.append(name)

    synonyms = [
        value
        for value in (_text_or_none(item) for item in (node.get("synonyms") or []))
        if value
    ]

    aired_on = node.get("airedOn") or {}
    released_on = node.get("releasedOn") or {}
    year = None
    if isinstance(aired_on, dict):
        year = _int_or_none(aired_on.get("year"))
    if year is None and isinstance(released_on, dict):
        year = _int_or_none(released_on.get("year"))

    return AnimeMetadata(
        shikimori_id=shikimori_id,
        title_ru=_text_or_none(node.get("russian")),
        title_original=_text_or_none(node.get("name")) or f"Аниме #{shikimori_id}",
        title_english=_text_or_none(node.get("english")),
        description=_text_or_none(node.get("description")),
        genres=genres,
        synonyms=synonyms,
        year=year,
        score=_score_or_none(node.get("score")),
        episodes=_int_or_none(node.get("episodes")),
        kind=_text_or_none(node.get("kind")),
        status=_text_or_none(node.get("status")),
        shikimori_url=_absolute_url(node.get("url"), base_url),
        poster_urls=poster_urls,
    )


def _post_graphql(
    query: str, variables: dict[str, Any], endpoint: str | None = None
) -> dict[str, Any]:
    try:
        response = requests.post(
            endpoint or config.SHIKIMORI_GRAPHQL_URL,
            json={"query": query, "variables": variables},
            headers=_headers(),
            timeout=config.API_TIMEOUT,
        )
    except requests.Timeout as exc:
        raise ShikimoriError("Shikimori не ответил вовремя.") from exc
    except requests.RequestException as exc:
        raise ShikimoriError("Не удалось подключиться к Shikimori.") from exc

    if response.status_code == 429:
        raise ShikimoriError("Shikimori временно ограничил частоту запросов.")
    if response.status_code >= 400:
        logger.warning(
            "Shikimori вернул HTTP %s: %s",
            response.status_code,
            response.text[:500],
        )
        raise ShikimoriError(f"Shikimori вернул ошибку HTTP {response.status_code}.")

    try:
        payload = response.json()
    except ValueError as exc:
        raise ShikimoriError("Shikimori вернул некорректный ответ.") from exc

    if not isinstance(payload, dict):
        raise ShikimoriError("Shikimori вернул неожиданный формат ответа.")

    errors = payload.get("errors")
    if errors:
        # Полный ответ GrapQL-ошибок пишем в лог, пользователю показываем короткий текст.
        logger.warning("Ошибки GraphQL Shikimori: %s", errors)
        raise ShikimoriError("Shikimori вернул ошибку запроса.")

    data = payload.get("data")
    if not isinstance(data, dict):
        raise ShikimoriError("В ответе Shikimori нет данных.")
    return data


def search_anime(
    query: str, limit: int, endpoint: str | None = None
) -> list[AnimeMetadata]:
    """Ищет аниме по русскому или английскому названию."""
    data = _post_graphql(
        _SEARCH_QUERY,
        {"search": query, "limit": max(1, min(int(limit), 50))},
        endpoint=endpoint,
    )
    nodes = data.get("animes") or []
    result: list[AnimeMetadata] = []
    for node in nodes:
        if isinstance(node, dict):
            metadata = _metadata_from_node(node, base_url=endpoint)
            if metadata is not None:
                result.append(metadata)
    return result


def fetch_anime(
    shikimori_id: str, endpoint: str | None = None
) -> AnimeMetadata:
    """Загружает подробные метаданные одного аниме по его id."""
    data = _post_graphql(
        _ANIME_BY_ID_QUERY,
        {"ids": str(shikimori_id), "limit": 1},
        endpoint=endpoint,
    )
    nodes = data.get("animes") or []
    if not nodes:
        raise ShikimoriNotFound("Аниме не найдено на Shikimori.")
    node = nodes[0]
    metadata = (
        _metadata_from_node(node, base_url=endpoint)
        if isinstance(node, dict)
        else None
    )
    if metadata is None:
        raise ShikimoriNotFound("Аниме не найдено на Shikimori.")
    return metadata


def _detect_image_extension(header: bytes, content_type: str) -> str | None:
    if header.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp"

    mime = content_type.split(";", 1)[0].strip().lower()
    return {
        "image/jpeg": "jpg",
        "image/jpg": "jpg",
        "image/png": "png",
        "image/webp": "webp",
        "image/gif": "gif",
    }.get(mime)


def _download_one_poster(shikimori_id: str, url: str) -> str:
    """Скачивает постер во временный файл ОС и сохраняет его в папку проекта."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        raise PosterDownloadError("Некорректная ссылка на обложку.")

    temp_path: str | None = None
    try:
        with requests.get(
            url,
            headers=_headers(accept="image/avif,image/webp,image/apng,image/*,*/*;q=0.8"),
            timeout=config.POSTER_TIMEOUT,
            stream=True,
        ) as response:
            if response.status_code != 200:
                raise PosterDownloadError(
                    f"Не удалось скачать обложку: HTTP {response.status_code}."
                )

            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    if int(content_length) > config.MAX_POSTER_BYTES:
                        raise PosterDownloadError("Обложка слишком большая.")
                except ValueError:
                    pass

            content_type = response.headers.get("Content-Type", "")

            # Сначала пишем во временный файл локальной ОС, а не на сетевой диск.
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix="anime-shelf-poster-",
                suffix=".part",
                delete=False,
            ) as temp_file:
                temp_path = temp_file.name
                header = b""
                hasher = hashlib.sha256()
                total = 0

                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    if len(header) < 64:
                        header += chunk[: 64 - len(header)]
                    total += len(chunk)
                    if total > config.MAX_POSTER_BYTES:
                        raise PosterDownloadError("Обложка слишком большая.")
                    hasher.update(chunk)
                    temp_file.write(chunk)

        if total == 0:
            raise PosterDownloadError("Shikimori вернул пустой файл обложки.")

        extension = _detect_image_extension(header, content_type)
        if extension is None:
            raise PosterDownloadError("Файл обложки не является поддерживаемым изображением.")

        safe_id = re.sub(r"[^0-9A-Za-z_-]", "", str(shikimori_id)) or "anime"
        filename = f"poster-{safe_id}-{hasher.hexdigest()[:12]}.{extension}"

        storage_errors: list[str] = []
        for directory in config.POSTER_STORAGE_DIRS:
            target = directory / filename
            try:
                directory.mkdir(parents=True, exist_ok=True)

                # Такой же файл уже сохранён — перезаписывать не нужно.
                if target.is_file() and target.stat().st_size == total:
                    return filename

                # Остаток прошлой неудачной записи мог остаться на диске.
                if target.exists():
                    target.unlink()

                # Копируем напрямую, без os.replace на сетевой папке.
                shutil.copyfile(temp_path, target)

                if storage_errors:
                    logger.warning(
                        "Обложка %s сохранена в запасную папку %s. "
                        "Ошибки основной папки: %s",
                        shikimori_id,
                        directory,
                        "; ".join(storage_errors),
                    )
                return filename
            except OSError as exc:
                storage_errors.append(f"{directory}: {exc}")
                # Не оставляем недописанный файл, который мог бы перекрыть
                # рабочую копию в следующей папке.
                try:
                    if target.exists():
                        target.unlink()
                except OSError:
                    pass

        if storage_errors:
            raise PosterStorageError(
                "Не удалось сохранить обложку: " + "; ".join(storage_errors)
            )
        raise PosterStorageError(
            "Не удалось сохранить обложку: нет доступных папок для сохранения."
        )
    except PosterDownloadError:
        raise
    except requests.RequestException as exc:
        raise PosterDownloadError("Не удалось скачать обложку с Shikimori.") from exc
    except OSError as exc:
        raise PosterStorageError(f"Не удалось сохранить обложку: {exc}") from exc
    finally:
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                pass


def download_poster(shikimori_id: str, poster_urls: Sequence[str]) -> str:
    """Пробует ссылки по порядку и возвращает имя сохранённого файла."""
    if not poster_urls:
        raise PosterDownloadError("У аниме нет ссылки на обложку.")

    last_error: PosterDownloadError | None = None
    for poster_url in poster_urls:
        try:
            return _download_one_poster(shikimori_id, poster_url)
        except PosterDownloadError as exc:
            last_error = exc
            logger.warning(
                "Не удалось скачать постер %s (%s): %s",
                shikimori_id,
                urlsplit(poster_url).netloc,
                exc,
            )

    raise last_error or PosterDownloadError("Не удалось скачать обложку с Shikimori.")
