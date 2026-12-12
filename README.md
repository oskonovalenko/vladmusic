# Music Aggregator

```
music-aggregator/
├── README.md
├── backend/                      # FastAPI (этот шаг)
│   ├── requirements.txt
│   ├── .env.example
│   ├── app/
│   │   ├── main.py               # create_app(), lifespan, CORS
│   │   ├── config.py             # настройки из .env
│   │   ├── models.py             # UnifiedTrack и остальные схемы (camelCase в JSON)
│   │   ├── db.py                 # SQLite: likes, playlists, match_cache
│   │   ├── ytdlp_utils.py        # извлечение прямой аудиоссылки
│   │   ├── providers/            # base, youtube_music, soundcloud, spotify, apple
│   │   ├── services/             # dedupe, search, resolver, cache
│   │   └── routers/              # search, stream, library
│   ├── tests/test_backend.py
│   └── data/                     # library.db (создаётся сам)
└── frontend/                     # React + TS + Tailwind (следующий шаг)
```

## Запуск
```
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # впишите SPOTIFY_CLIENT_ID / SECRET (без них Spotify просто отключён)
uvicorn app.main:app --reload     # http://localhost:8000/docs
pytest
```

## Подключение плеера Resonance
Плеер уже лежит в `backend/static/index.html`, поэтому проще всего открыть `http://localhost:8000/` — плеер и API
на одном origin, CORS не нужен. В боковом меню: **«Агрегатор (4 площадки)»** — поиск, ▶ (играть сразу) и «+ В медиатеку».
Если плеер открыт как артефакт Claude, укажите в окне агрегатора адрес `http://localhost:8000`: бэкенд разрешает
origin `*.claudeusercontent.com` / `claude.ai` и отвечает на Private Network Access preflight. Браузер или песочница
артефакта всё равно могут заблокировать запросы к localhost — тогда открывайте плеер через `localhost:8000`.

## API
| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/search?q=&limit=&sources=` | параллельный поиск, дедупликация, бейджи в `availableOn`, ошибки площадок в `errors` |
| POST | `/api/resolve` | тело = UnifiedTrack; для Spotify/Apple находит эквивалент на YouTube Music |
| GET | `/api/audio?id=` | прокси аудио с поддержкой Range для `<audio src>` |
| GET/POST/DELETE | `/api/library/likes` | лайки (`DELETE ?id=`) |
| CRUD | `/api/playlists`, `/api/playlists/{id}/tracks`, `/order` | общие плейлисты из разных площадок |

---

## Плеер отдельно

`index.html` в корне репозитория — актуальный Resonance (один файл, без сборки): откройте его в браузере или через любой статический сервер. Для поиска по 4 площадкам запустите бэкенд (см. выше) и укажите его адрес в окне «Агрегатор». `ambient.mjs` — отдельный модуль динамических цветов фона.

**Демо-режим.** Если открыть плеер по адресу `*.github.io` или добавить `?demo` к ссылке, в пустой библиотеке автоматически появятся 3 оригинальных трека (синтезируются в браузере) с обложками и синхронизированным текстом. Свои данные демо не затрагивает.
