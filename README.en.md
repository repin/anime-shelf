# Anime Shelf

**Language:** English · [Русский](README.md)

Anime Shelf is a local tracker for the anime you have watched. It searches titles via Shikimori and stores posters, descriptions, notes, your personal rating, tags, and tag templates. It runs as a web page on your computer, and all data is stored locally in SQLite. No registration is required.

## Screenshot

![Illustrative mockup of the Anime Shelf interface with fictional cards and abstract poster placeholders](docs/screenshots/main.png)

*Illustrative mockup. Titles, posters, ratings, tags, and other data are fictional; no real library is shown.*

## Features

- Search anime by Russian or English title via Shikimori and add them to your personal list.
- High-quality poster, description, genres, year, episode count, and Shikimori score.
- Personal 1–10 rating, tags, and tag templates. They are stored separately from the Shikimori score and genres and appear as separate badges.
- Tag templates: save your current tags, apply a template with one click, and manage templates.
- Search and filters for your list: by title, multiple personal ratings (including "No rating"), and tags. For multiple tags, choose "All selected" or "Any selected".
- "Watched long ago" checkbox when adding: the entry gets the date 01.01.2025 and moves to the end of the list.
- Notes, a full anime card, editing, and removing entries from the list.
- Access to your saved library without the internet and export the list to JSON.

## Requirements

- Python 3.10 or newer.
- Internet access for installing dependencies and adding new anime. Already saved data works offline.
- A modern browser.

## Running

### Windows

1. Download the project with **Code → Download ZIP** and unpack it. You can also clone the repository: `git clone https://github.com/repin/anime-shelf.git`.
2. Double-click `start.bat`.

The script finds Python, creates the `.venv` environment, installs dependencies, and opens [http://localhost:8000](http://localhost:8000) in your browser. The first run requires internet access and may take about a minute.

Keep the terminal window open while using the application. Stop it with `Ctrl+C` or by closing the window. On later runs, the dependencies are already installed.

If the browser does not open, visit [http://localhost:8000](http://localhost:8000) manually.

The project can also be stored on a network share using a UNC path such as `\\server\share\anime-list`. `start.bat` uses `pushd`; a Windows warning about UNC paths can be ignored.

### Manual launch

Windows:

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

If `py` is not available, use `python`.

macOS and Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

## Usage

The interface is currently in Russian; Russian button labels are quoted below with English translations.

1. Enter a title in the top field and click **«Добавить»** (Add). Search works by Russian and English title.
2. Select a title from the results. If you watched it long ago, tick **«Просмотрено давно»** (Watched long ago), then click **«Добавить»** (Add).
3. Open the card by clicking its poster or title. There you can write a note and click **«Сохранить»** (Save).
4. In **«Мои данные»** (My data), choose a personal rating or add a tag — they are saved immediately. **«Сохранить как шаблон»** (Save as template) creates a template from the current tags, **«Управлять»** (Manage) opens the list of templates, and clicking a template applies its tags.
5. The panel under **«В списке»** (In the list) searches by title and filters the list by ratings and tags. **«Сбросить фильтры»** (Reset filters) shows the full list again.
6. The pencil and trash buttons on a card open its note and delete it. **«Экспорт JSON»** (Export JSON) at the top downloads the text data of the list.

## Data and backup

Everything is stored inside the project folder:

- `data/anime.db` — the list, notes, ratings, tags, templates, and metadata cache;
- `data/posters/` — downloaded posters. If this folder is not writable (for example, on a network share), the poster is stored in `data/` next to the database.

The `data/` folder is created automatically on first launch. You can move it elsewhere by setting `ANIME_DATA_DIR`.

**Full backup:** stop the application and copy the whole `data/` folder. To restore, stop the application and replace `data/` with the saved copy.

**JSON export** contains the list, notes, personal ratings, tags, and templates, but not the poster images themselves.

## Online search and offline mode

Already added anime, posters, notes, ratings, tags, templates, and filters work without the internet.

Search tries Shikimori first. If it is unavailable, the application automatically uses the backup mirror Shiki RIP; if that is unavailable too, it searches the local cache. The source of the results is shown in the search window. Adding a new title that is not in the local cache requires access to Shikimori or the mirror.

Shiki RIP is a third-party unofficial service and mirror of Shikimori. It is not owned or controlled by the author of this project; its availability, content, and terms may change. The fallback is enabled by default. It can be disabled by setting the `SHIKIMORI_FALLBACK_GRAPHQL_URL` environment variable to an empty value, so that the application contacts only Shikimori.

## Settings

Environment variables are read at startup:

| Variable | Default | Purpose |
| --- | --- | --- |
| `ANIME_DATA_DIR` | `<project folder>/data` | Directory for the database and posters |
| `SHIKIMORI_GRAPHQL_URL` | `https://shikimori.io/api/graphql` | Primary Shikimori GraphQL endpoint |
| `SHIKIMORI_FALLBACK_GRAPHQL_URL` | `https://sakura.shikimori.site/api/graphql` | Backup mirror; an empty value disables the fallback |
| `SHIKIMORI_USER_AGENT` | `AnimeShelf/1.0 (local personal anime collection)` | User-Agent for requests to Shikimori and the mirror |
| `HOST` | `127.0.0.1` | Listen address |
| `PORT` | `8000` | Application port |
| `NO_BROWSER` | not set | `1` disables opening the browser automatically |

`HOST` defaults to local access only. The application has no password, so do not expose it on `0.0.0.0` unless you really need to.

## Privacy

- The browser communicates only with the local server.
- The server contacts Shikimori, and when it is unavailable, the backup mirror Shiki RIP. No other external services are used.
- Notes, personal ratings, tags, templates, and filters are not sent anywhere and stay in the local SQLite database.
- No registration, analytics, ads, or cloud sync.

## Legal notice

- Anime Shelf is an independent, unofficial project. It is not affiliated with, endorsed by, or supported by Shikimori, Shiki RIP, or the rights holders of anime titles.
- The MIT License applies only to the project's source code. It grants no rights to titles, descriptions, posters, logos, databases, or any other third-party materials.
- Material from Shikimori and the mirror is loaded at runtime through their external interfaces and stored in the user's local database for personal use. The repository does not contain an anime database or a collection of downloaded posters; the image above is a fictional illustrative mockup.
- Users are responsible for complying with the terms of Shikimori, Shiki RIP, the rights of copyright holders, and applicable law when using the application and the material they load.

## License

The project's source code is released under the MIT License. © 2026 Александр. See [LICENSE](LICENSE).
