# selfchart-api

Selfchart backend (FastAPI): study files, blood pressure readings, conversations with Claude, reports and memory.
Data is stored in SQLite (async SQLAlchemy, Alembic migrations), uploaded files in `FILES_DIR`.
See the [root README](../README.md) for what the app does, the disclaimer and the license.

## Requirements

- Python 3.12
- [uv](https://docs.astral.sh/uv/)

## Setup

```bash
uv sync
cp .env.example .env
mkdir -p ../data/files
uv run --env-file .env alembic upgrade head
```

Settings are read from environment variables (in development from `.env` via `--env-file`). If a setting is missing
or invalid, the API refuses to start.

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | SQLite database, in development `sqlite+aiosqlite:///../data/selfchart.db` (root `data/` folder) |
| `FILES_DIR` | Folder for uploaded files, must exist; in development `../data/files` |
| `SESSION_COOKIE_SECURE` | `true` when served over HTTPS, `false` for `http://localhost` |

API keys (Anthropic, Garmin Connect Personal API) are added in the app under Settings, not in `.env`.
`.env` is not in git.

## Run

```bash
uv run --env-file .env fastapi dev app/main.py
```

API: <http://localhost:8000>, docs: <http://localhost:8000/docs>

In Docker the container runs the migrations first and then `fastapi run` as a non-root user; settings come from the
root `docker-compose.yml`.

## Command line tools

```bash
uv run --env-file .env python manage.py create-user <username>              # the only user (or create it in the UI)
uv run --env-file .env python manage.py import-analyses <folder>            # files named kind_ddmmyyyy[_n].pdf|txt
uv run --env-file .env python manage.py import-blood-pressure <file>        # lines: dd.mm.yyyy hh:mm 120/80 60 [note]
uv run --env-file .env python manage.py sync-trainings                      # new trainings from Garmin Connect
uv run --env-file .env python manage.py garmin-fields                       # field names and types of the latest activity
```

Imports skip file names and measurement times that already exist, so they can be repeated.

## Endpoints

Everything except `/api/auth/*` and `/api/health` requires a signed-in user (session cookie).

| Prefix | Content |
|---|---|
| `/api/auth` | `setup`, `login`, `logout`, `me`, `me/language` |
| `/api/analyses` | study files: list, kinds, upload, file (`?download=true`), edit, delete |
| `/api/blood-pressure` | blood pressure readings: list, add, edit, delete |
| `/api/trainings` | trainings: list; `POST /sync` imports new ones from Garmin Connect |
| `/api/conversations` | conversations; `POST /{id}/messages` streams Claude's answer as SSE |
| `/api/reports` | reports |
| `/api/memories` | Claude's memory files |
| `/api/settings` | API keys, instructions for Claude, change log |

Errors have the form `{"detail": {"code", "params"}}`; the UI translates the code.

Request and response content (questions, answers, files) is never written to logs.

## Tests

```bash
uv run pytest
```
