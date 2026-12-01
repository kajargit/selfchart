# Selfchart

A self-hosted personal health record: keep your medical study files, blood pressure readings and trainings in one
place and talk about them with Claude. The UI is in English and Estonian.

> **Disclaimer.** Selfchart is a personal hobby project, not a medical device or a health service. The author is not
> a medical professional, and nothing in the app or this repository is medical advice, diagnosis or treatment.
> AI-generated answers can be wrong, incomplete or made up – always discuss your health and test results with a
> doctor. Study files and questions you ask are sent to the Anthropic API under your own key. You are responsible
> for securing your installation and data. The software is provided "as is", without warranty of any kind; the
> author is not liable for any damages arising from its use (see the [license](LICENSE)).

## Features

- **Home** — latest blood pressure, this week's trainings, recent studies and conversations at a glance
- **Studies** — upload PDF and text files (lab results, imaging reports, …) with a date and a kind, preview and
  download them
- **Blood pressure** — enter systolic, diastolic and pulse with date and time, chart and table, edit and delete
- **Trainings** — import your activities from Garmin Connect (optional): summary with a 150-minute weekly goal,
  volume chart by sport, consistency calendar and list, filtered by period and sport
- **Conversation** — ask Claude about your health; Claude reads the studies, blood pressure readings and
  trainings it needs and shows under each answer which ones it read
- **Reports** — save an answer as a report, view and print it
- **Memory** — notes Claude keeps between conversations (medication, diagnoses, preferences); you can view, edit and
  delete them
- **Settings** — API keys, your own instructions for Claude, settings change log

## Requirements

- [Docker](https://docs.docker.com/get-docker/) with Docker Compose
- An [Anthropic](https://console.anthropic.com) API key — **paid**: conversations call the Claude API and you are
  billed by Anthropic for usage
- Optional: a [Garmin Connect Personal API](https://developer.garmin.com/gc-developer-program/personal/personal-api/)
  key for importing trainings (created in Garmin Connect under Settings → Personal API Key)

Keys are entered in the app (**Settings**), not in a file. Location fields and your Garmin profile data are not
stored.

## Quick start

```bash
git clone https://github.com/kajargit/selfchart.git
cd selfchart
docker compose up -d --build
```

No `.env` file is needed: Docker Compose has defaults for every server setting (see *Configuration*).

1. Open <http://localhost:8080>. On the first start the page shows **Create your account**: read and accept the
   disclaimer, then choose a username and password. Selfchart supports **one user per installation**; after the
   account exists, the page shows the normal sign-in.
2. In **Settings → API keys** add the Anthropic key (confirm with your password).
3. Optional: add the Garmin key in **Settings** and press **Refresh from Garmin** under **Trainings**.
4. Add studies under **Studies** and readings under **Blood pressure**, then ask Claude in **Conversation**.

The database is created automatically in `./data/selfchart.db` and migrated on every start.

## Configuration

**In the app (Settings):** API keys and instructions for Claude. Saving a key asks for your password, and every
change is recorded in the settings log. After saving, a key is never shown again, only its last four characters.

> API keys are stored in `./data/selfchart.db` as plain text. Treat the `data/` folder and its backups like a
> password file.

**Server settings (`.env` in the project root, optional):**

| Variable | Docker default | Meaning |
|---|---|---|
| `SELFCHART_PORT` | `8080` | Host port of the app (bound to `127.0.0.1` only) |
| `SESSION_COOKIE_SECURE` | `false` | `true` when served over HTTPS, `false` for `http://localhost` |

```bash
docker compose ps              # status and health checks
docker compose logs -f api     # API logs
docker compose down            # stop (data is kept)
```

```
browser ──▶ localhost:8080 ──▶ ui (nginx) ──/api──▶ api (FastAPI :8000) ──▶ Claude API
                                                     └── /data  ◀ ./data (SQLite + uploaded files)
```

## Data and privacy

- All data is in `./data/` (not in git): the SQLite database `selfchart.db` and uploaded files in `files/`.
- Nothing leaves your machine except requests to the Anthropic API: your question, the conversation so far, the
  files, readings and trainings Claude chooses to read, and its memory notes. See Anthropic's terms and privacy
  policy for how they handle API data.
- Trainings are only downloaded from Garmin Connect when you press **Refresh from Garmin**; nothing is sent to
  Garmin except your API key.
- The app listens on `127.0.0.1` only and has no HTTPS. Do not expose it to the internet as is.
- Back up by copying `data/` while the app is stopped:

  ```bash
  docker compose stop
  cp -r data data-backup
  docker compose start
  ```

- Update: `git pull && docker compose up -d --build`. Migrations run automatically on start.

## Importing existing data

Copy the files into `./data/import/` and run:

```bash
docker compose exec api python manage.py import-analyses /data/import                    # kind_ddmmyyyy[_n].pdf|txt
docker compose exec api python manage.py import-blood-pressure /data/import/readings.txt  # dd.mm.yyyy hh:mm 120/80 60 [note]
docker compose exec api python manage.py sync-trainings                                 # new trainings from Garmin
```

Files and readings that already exist are skipped, so an import can be repeated.

## Development without Docker

Requirements: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js and npm. Details in
[selfchart-api](selfchart-api/README.md) and [selfchart-ui](selfchart-ui/README.md).

```bash
cd selfchart-api
cp .env.example .env
mkdir -p ../data/files
uv run --env-file .env alembic upgrade head
uv run --env-file .env fastapi dev app/main.py     # http://localhost:8000
uv run pytest

cd ../selfchart-ui
npm install
npm start                                          # http://localhost:4200
```

Development and Docker use the same `data/` folder. Do not run both at the same time (SQLite).

```
selfchart-api/    FastAPI backend (app/, alembic/ migrations, tests/)
selfchart-ui/     Angular frontend (src/app/, src/i18n/ translations)
data/             SQLite database and uploaded files (created on first start, not in git)
```

## Third-party services

Selfchart is an independent project and is not affiliated with, endorsed by or sponsored by Anthropic, Garmin,
TEHIK or the Estonian health information system (Digilugu), or any healthcare provider. Their names are used only
to describe what the app connects to or works with. You are responsible for following the terms of each service you
use with your own keys and accounts.

## License

Selfchart is licensed under the [MIT License](LICENSE).

---

## Eesti keeles

Selfchart on isehostitav isiklik terviseandmete rakendus: uuringufailid, vererõhu mõõtmised ja treeningud ühes
kohas ning vestlus Claude'iga nende üle. Kasutajaliides on eesti ja inglise keeles.

> **Lahtiütlus.** Selfchart on isiklik hobiprojekt, mitte meditsiiniseade ega terviseteenus. Autor ei ole
> meditsiinitöötaja ning rakendus ei anna meditsiinilist nõu, diagnoosi ega ravi. AI vastused ei pruugi olla
> õiged: need võivad sisaldada vigu, puudusi või väljamõeldud fakte – aruta tervise küsimusi ja analüüside
> tulemusi arstiga. Küsimused ja loetud failid saadetakse sinu võtmega Anthropicu API-le. Paigalduse ja andmete
> turvamise eest vastutad sina. Tarkvara antakse „nagu on“, ilma garantiita; autor ei vastuta kasutamisest
> tekkinud kahju eest.

Litsents: MIT (`LICENSE`). Projekt ei ole seotud Anthropicu, Garmini, TEHIK-u, Digiloo ega ühegi
tervishoiuteenuse osutajaga.

**Kiire algus**

1. `git clone https://github.com/kajargit/selfchart.git && cd selfchart`
2. `docker compose up -d --build` (`.env` faili pole vaja)
3. Ava <http://localhost:8080>, loe ja kinnita lahtiütlus ning loo konto. Paigalduse kohta on üks kasutaja.
4. **Seaded → API võtmed**: lisa Anthropicu (tasuline) API võti. Võti hoitakse andmebaasis avatekstina.
5. Valikuline: lisa seadetes Garmin Connecti Personal API võti ja vajuta **Treeningud** all
   **Värskenda Garminist**.

Andmed on kaustas `./data/` (gitist väljas). Rakendus on kättesaadav ainult sellest arvutist (`127.0.0.1`) ja ilma
HTTPS-ita – ära tee seda internetist kättesaadavaks.
