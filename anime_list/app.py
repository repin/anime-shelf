"""Сборка FastAPI-приложения."""

from __future__ import annotations

import re

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from . import api, config, db

_INDEX_CSP = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self' 'unsafe-inline'; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

# Имя файла обложки, которое создаёт shikimori.py.
_POSTER_NAME_RE = re.compile(
    r"^poster-[A-Za-z0-9_-]+-[0-9a-f]{12}\.(?:jpg|jpeg|png|webp|gif)$"
)


def create_app() -> FastAPI:
    # Папки и таблицы создаются при старте. Повторный запуск ничего не ломает.
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.POSTERS_DIR.mkdir(parents=True, exist_ok=True)
    db.init_db()

    # Интерактивную документацию отключаем: она подтягивает Swagger UI с CDN,
    # а приложению не нужны внешние запросы, кроме Shikimori.
    app = FastAPI(
        title="Аниме-полка",
        version="1.0.0",
        description="Локальный список просмотренного аниме. Работает без облака.",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    app.include_router(api.router)

    # Обложки лежат в data/posters, а при недоступности этой папки на сетевом
    # диске — рядом с anime.db в data/. Наружу отдаём только файлы с ожидаемым
    # именем, чтобы случайно не открыть базу данных.
    @app.get("/media/posters/{filename}", include_in_schema=False)
    def poster(filename: str) -> FileResponse:
        if not _POSTER_NAME_RE.fullmatch(filename):
            raise HTTPException(status_code=404, detail="Обложка не найдена.")

        for directory in config.POSTER_STORAGE_DIRS:
            candidate = directory / filename
            if candidate.is_file():
                return FileResponse(candidate)

        raise HTTPException(status_code=404, detail="Обложка не найдена.")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy", _INDEX_CSP)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(
            config.INDEX_FILE,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    return app
