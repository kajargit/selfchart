# selfchart-ui

Selfchart frontend: Angular 22, Tailwind CSS 4, translations with ngx-translate (English and Estonian).
See the [root README](../README.md) for what the app does, the disclaimer and the license.

## Requirements

- Node.js and npm
- A running [selfchart-api](../selfchart-api) at `http://localhost:8000`

## Run

```bash
npm install
npm start
```

Open <http://localhost:4200>. The dev server forwards `/api` requests to the API (`proxy.conf.json`), so no CORS
setup is needed.

## Build

```bash
npm run build
```

The output goes to `dist/`. In Docker (`Dockerfile`) the app is built in a Node container and served by nginx on
port 8080 (`nginx.conf`: SPA fallback, `/api/` proxied to the API without buffering so the SSE stream reaches the
browser immediately, uploads up to 21 MB). Start it with the root `docker-compose.yml`.

## Routes

All routes except `/login` require a signed-in user. Every page except the sign-in is loaded lazily, when it is
first opened.

| Route | Content |
|---|---|
| `/login` | Account creation on first start (with the disclaimer to accept), sign-in afterwards |
| `/home` | Home: latest blood pressure, this week's trainings, recent studies and conversations |
| `/analyses` | Studies: list by study date, preview, upload (PDF or UTF-8 text), edit, delete, download |
| `/blood-pressure` | Blood pressure: add and edit readings, chart (7/30/90 days or all), table |
| `/trainings` | Trainings from Garmin Connect: refresh, period and sport filters, summary with the 150 min weekly goal, volume chart, consistency calendar, list |
| `/conversations` | Opens the latest conversation, or a new one |
| `/conversations/<id>` | Conversation list and chat; the answer streams in as markdown, with the studies, readings and trainings Claude read |
| `/reports` | Saved answers: view, print, delete |
| `/memory` | Claude's memory notes: view, edit, delete |
| `/settings` | API keys, instructions for Claude, language, settings change log |

## Layout

```
src/
├── i18n/                 et.ts, en.ts translations
└── app/
    ├── app.*             root component, routes, providers
    ├── shell.*           left navigation rail and user menu
    ├── home/             home page cards
    ├── auth/             sign-in and account creation, guard, interceptor
    ├── analyses/         studies list, preview, upload
    ├── blood-pressure/   readings form, chart, table
    ├── trainings/        trainings page, period and sport filters, statistics, charts
    ├── conversations/    conversation list, chat, SSE reading
    ├── reports/          reports list and view, saving an answer
    ├── memory/           memory notes
    ├── settings/         API keys, instructions, audit log
    ├── confirm/          confirmation dialog (instead of the browser's confirm)
    ├── date-input/       date field in dd.mm.yyyy format with a calendar
    ├── errors.ts         API error codes → translated messages
    └── local-time.ts     date and time pipes
```

API errors come as `{"detail": {"code", "params"}}`; the UI shows the translation of `errors.<code>`.
