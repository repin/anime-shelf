"""HTTP-маршруты приложения."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Response, status

from . import services
from .schemas import (
    AnimeCreate,
    AnimeOut,
    AnimeRatingUpdate,
    AnimeUpdate,
    SearchResponse,
    TagCreate,
    TagOut,
    TagTemplateApply,
    TagTemplateOut,
    TagTemplatePayload,
)

router = APIRouter(prefix="/api", tags=["Аниме"])


def _http_error(error: services.ServiceError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.detail)


@router.get("/animes", response_model=list[AnimeOut])
def list_animes() -> list[AnimeOut]:
    """Все аниме из локального списка."""
    return services.list_animes()


@router.post("/animes", response_model=AnimeOut, status_code=status.HTTP_201_CREATED)
def add_anime(payload: AnimeCreate) -> AnimeOut:
    """Добавляет аниме по id Shikimori, сохраняя обложку и метаданные локально."""
    try:
        return services.add_anime(
            payload.shikimori_id, watched_long_ago=payload.watched_long_ago
        )
    except services.ServiceError as error:
        raise _http_error(error) from error


@router.patch("/animes/{entry_id}/rating", response_model=AnimeOut)
def update_anime_rating(entry_id: int, payload: AnimeRatingUpdate) -> AnimeOut:
    """Меняет личную оценку (1–10) или сбрасывает её."""
    try:
        return services.update_rating(entry_id, payload.my_rating)
    except services.ServiceError as error:
        raise _http_error(error) from error


@router.post("/animes/{entry_id}/tags", response_model=AnimeOut)
def add_anime_tag(entry_id: int, payload: TagCreate) -> AnimeOut:
    """Добавляет личный тег к записи. Новый тег сразу попадает в библиотеку."""
    try:
        return services.add_tag(entry_id, payload.name)
    except services.ServiceError as error:
        raise _http_error(error) from error


@router.delete("/animes/{entry_id}/tags/{tag_id}", response_model=AnimeOut)
def remove_anime_tag(entry_id: int, tag_id: int) -> AnimeOut:
    """Убирает тег с записи. Сам тег и шаблоны остаются в библиотеке."""
    try:
        return services.remove_tag(entry_id, tag_id)
    except services.ServiceError as error:
        raise _http_error(error) from error


@router.post("/animes/{entry_id}/tags/apply-template", response_model=AnimeOut)
def apply_anime_template(entry_id: int, payload: TagTemplateApply) -> AnimeOut:
    """Добавляет к записи все теги выбранного шаблона."""
    try:
        return services.apply_template(entry_id, payload.template_id)
    except services.ServiceError as error:
        raise _http_error(error) from error


@router.patch("/animes/{entry_id}", response_model=AnimeOut)
def update_anime(entry_id: int, payload: AnimeUpdate) -> AnimeOut:
    """Меняет заметку к записи."""
    try:
        return services.update_note(entry_id, payload.note)
    except services.ServiceError as error:
        raise _http_error(error) from error


@router.delete("/animes/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_anime(entry_id: int) -> Response:
    """Удаляет запись из списка (кэш метаданных и обложка остаются на диске)."""
    try:
        services.delete_anime(entry_id)
    except services.ServiceError as error:
        raise _http_error(error) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tags", response_model=list[TagOut])
def list_tags() -> list[TagOut]:
    """Все личные теги, доступные для подсказок и шаблонов."""
    return services.list_tags()


@router.get("/tag-templates", response_model=list[TagTemplateOut])
def list_tag_templates() -> list[TagTemplateOut]:
    """Все шаблоны тегов."""
    return services.list_templates()


@router.post(
    "/tag-templates",
    response_model=TagTemplateOut,
    status_code=status.HTTP_201_CREATED,
)
def create_tag_template(payload: TagTemplatePayload) -> TagTemplateOut:
    """Создаёт именованный набор тегов."""
    try:
        return services.create_template(payload.name, payload.tag_ids)
    except services.ServiceError as error:
        raise _http_error(error) from error


@router.patch("/tag-templates/{template_id}", response_model=TagTemplateOut)
def update_tag_template(
    template_id: int, payload: TagTemplatePayload
) -> TagTemplateOut:
    """Меняет название и/или состав шаблона."""
    try:
        return services.update_template(template_id, payload.name, payload.tag_ids)
    except services.ServiceError as error:
        raise _http_error(error) from error


@router.delete(
    "/tag-templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_tag_template(template_id: int) -> Response:
    """Удаляет шаблон; теги у аниме и в библиотеке остаются."""
    try:
        services.delete_template(template_id)
    except services.ServiceError as error:
        raise _http_error(error) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/search", response_model=SearchResponse)
def search_anime(
    q: str = Query(
        ...,
        min_length=1,
        max_length=100,
        description="Название аниме на русском или английском",
    ),
) -> SearchResponse:
    """Ищет на Shikimori. Если сервис недоступен, ищет по локальному кэшу."""
    try:
        return services.search_anime(q)
    except services.ServiceError as error:
        raise _http_error(error) from error


@router.get("/export")
def export_animes() -> Response:
    """Отдаёт JSON-файл со списком, заметками, тегами и шаблонами."""
    data = services.export_data()
    body = json.dumps(data, ensure_ascii=False, indent=2)
    date_part = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    filename = f"anime-shelf-backup-{date_part}.json"

    return Response(
        content=body,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok"}
