"""Pydantic-схемы запросов и ответов HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import config


class TagOut(BaseModel):
    id: int
    name: str


class AnimeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shikimori_id: str = Field(
        min_length=1,
        max_length=30,
        pattern=r"^\d+$",
        description="Числовой id аниме на Shikimori",
    )
    watched_long_ago: bool = Field(
        default=False,
        description="Добавить с датой 01.01.2025, чтобы аниме оказалось в конце списка",
    )


class AnimeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(max_length=config.MAX_NOTE_LENGTH)


class AnimeRatingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    my_rating: int | None = Field(..., ge=1, le=10)


class TagCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=config.MAX_TAG_LENGTH)


class TagTemplatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=config.MAX_TEMPLATE_NAME_LENGTH)
    tag_ids: list[int] = Field(min_length=1)


class TagTemplateOut(BaseModel):
    id: int
    name: str
    tags: list[TagOut] = Field(default_factory=list)


class TagTemplateApply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_id: int = Field(gt=0)


class AnimeOut(BaseModel):
    """Карточка аниме в списке пользователя."""

    id: int
    shikimori_id: str
    title: str
    title_ru: str | None = None
    title_original: str
    title_english: str | None = None
    description: str | None = None
    genres: list[str] = Field(default_factory=list)
    year: int | None = None
    score: float | None = None
    episodes: int | None = None
    kind: str | None = None
    status: str | None = None
    shikimori_url: str | None = None
    poster_url: str | None = None
    note: str
    my_rating: int | None = None
    my_tags: list[TagOut] = Field(default_factory=list)
    added_at: str
    updated_at: str


class SearchResultOut(BaseModel):
    """Результат поиска. Обложки здесь нет: браузер не ходит на Shikimori."""

    shikimori_id: str
    title: str
    title_ru: str | None = None
    title_original: str
    title_english: str | None = None
    description: str | None = None
    genres: list[str] = Field(default_factory=list)
    year: int | None = None
    score: float | None = None
    episodes: int | None = None
    kind: str | None = None
    status: str | None = None
    in_list: bool = False


class SearchResponse(BaseModel):
    query: str
    source: Literal["shikimori", "mirror", "cache"]
    results: list[SearchResultOut]
    warning: str | None = None
