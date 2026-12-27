"""Точка входа.

Запуск одной командой:

    python main.py

Приложение поднимется на http://localhost:8000 и откроет браузер.
Остановить сервер можно сочетанием Ctrl+C в терминале.
"""

from __future__ import annotations

import socket
import threading
import time
import webbrowser

import uvicorn

from anime_list import config
from anime_list.app import create_app

# Создаём приложение при импорте: это нужно и для `uvicorn main:app`.
app = create_app()


def _browser_url() -> tuple[str, str]:
    """Возвращает адрес для подключения и адрес для браузера."""
    connect_host = config.HOST
    if connect_host in {"0.0.0.0", "::"}:
        connect_host = "127.0.0.1"

    if connect_host in {"127.0.0.1", "localhost", "::1"}:
        url_host = "localhost"
    else:
        url_host = connect_host

    return connect_host, f"http://{url_host}:{config.PORT}"


def _open_browser_when_ready(host: str, port: int, url: str) -> None:
    """Ждёт, пока сервер начнёт принимать соединения, и открывает браузер."""
    for _ in range(100):
        try:
            with socket.create_connection((host, port), timeout=0.25):
                break
        except OSError:
            time.sleep(0.1)
    else:
        return
    webbrowser.open(url)


if __name__ == "__main__":
    connect_host, browser_url = _browser_url()

    if config.OPEN_BROWSER:
        threading.Thread(
            target=_open_browser_when_ready,
            args=(connect_host, config.PORT, browser_url),
            daemon=True,
        ).start()

    print(f"Anime Shelf: {browser_url}  (Ctrl+C to stop)", flush=True)
    uvicorn.run(app, host=config.HOST, port=config.PORT)
