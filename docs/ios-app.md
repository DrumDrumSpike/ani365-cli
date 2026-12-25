# API для будущего iOS-приложения

Приложение пользуется тем же сервером, что и Telegram Mini App. Сборка самого приложения в этот репозиторий не входит.

Библиотека, прогресс, сохранённые студия и качество и привязка Shikimori принадлежат тому же Telegram-пользователю. Токены Shikimori и ключи API остаются на сервере и в ответах не возвращаются.

## Сопряжение

1. Разрешённый пользователь отправляет боту `/app`.
2. Бот отвечает одноразовым кодом из 8 символов. Код действует 10 минут. Новый `/app` отменяет предыдущий неиспользованный код.
3. Приложение отправляет код без заголовка авторизации:

```http
POST /api/app/pair
Content-Type: application/json

{"code": "ABCD2345", "device_name": "iPhone"}
```

Успех, один раз:

```json
{"token": "<секрет>", "user_id": 42, "device_id": 3, "device_name": "iPhone"}
```

Неверный, просроченный и уже использованный код дают один ответ `401` с `detail`: `Код недействителен.`

4. Дальше каждый запрос несёт заголовок:

```http
Authorization: Bearer <секрет>
```

Токен нельзя класть в URL и нельзя писать в логи. Сервер хранит только хеш.

`/devices` показывает устройства. `/unpair <номер>` отключает одно, `/unpair all` — все. Приложение выходит само:

```http
DELETE /api/app/session
Authorization: Bearer <секрет>
```

Ответ `204`. Если пользователя убрали из allowlist, его устройства получают `403` на следующем запросе.

Запросы Mini App по-прежнему идут с `X-Telegram-Init-Data` или cookie `ani365_mini_session`.

## Эндпоинты

Все пути ниже, кроме `/api/app/pair`, требуют `Authorization: Bearer`.

### Профиль

`GET /api/me` → `{"user_id": 42, "anime365_connected": true, "shikimori_url": "https://…"}`.

### Библиотека

`GET /api/library` → `items`, `continue`, `new_episodes`, `groups`, `hentai_items`, `shikimori_connected`, `unlinked`.

Элемент списка содержит поля watchlist (`series_id`, `title`, `last_watched_episode_id`, `last_watched_episode_number`, `last_available_episode_id`, `last_available_episode_number`, …), `poster_url`, статус Shikimori и `playback`.

`playback`: `episode_id`, `position_seconds`, `duration_seconds`, `updated_at`, `translation_id`, `quality`, `preference_kind`, `preference_language`, `preference_studio`, `preference_quality`.

`POST /api/library` тело: `{"series_id": 55, "title": "…", "year": 2021, "series_type": "tv", "provider": "anime365"}`.

### Карточка тайтла

`GET /api/library/{series_id}` → `item`, `playback`, `episodes`, `list`, `next_episode_id`, `story_count`.

Эпизод: `id`, `number`, `title`, `type`, `extra`, `watched`.

`list`: `connected`, `linked`, `local_only`, `status`, `score`, `episodes`, `total`, `stale`, `progress`.

### Серии, переводы, качество

`GET /api/series/{series_id}/episodes` → `{"items": [эпизод, …]}`.

`GET /api/episodes/{episode_id}/translations?series_id=55` → `{"groups": [{"kind": "voice", "language": "ru", "label": "…", "items": [перевод, …]}]}`.

`GET /api/translations/{translation_id}/qualities?series_id=55` → `{"items": [1080, 720]}`.

`GET /api/library/{series_id}/episodes/{episode_id}/continuation` подбирает сохранённую студию и качество. При совпадении: `matched`, `translation_id`, `quality`, `saved_quality`, `kind`, `studio`, `label`, `stepped_down`, `reason`.

### Воспроизведение

```http
POST /api/play
Authorization: Bearer <секрет>
Content-Type: application/json

{"series_id": 55, "episode_id": 700, "translation_id": 800, "quality": 1080}
```

Ответ: `media_url`, `subtitle_url`, `subtitle_fonts`, `proxy_url`, `episode_number`.

`media_url` — прямая ссылка CDN. AVPlayer может открыть её без нашего заголовка. `proxy_url` и `subtitle_url` — пути этого сервера: каждый запрос, включая `Range`, должен нести `Authorization`. Билет в пути короткоживущий и привязан к владельцу.

### Прогресс

```http
POST /api/progress

{"series_id": 55, "episode_id": 700, "position_seconds": 120, "duration_seconds": 1400, "ended": false}
```

Ответ — текущий `playback` плюс `completed`.

### Загрузки

```http
POST /api/downloads

{"series_id": 55, "episode_id": 700, "translation_id": 800, "quality": 1080, "delivery": "browser"}
```

Задача: `id`, `status` (`queued`, `preparing`, `ready`, `failed`, …), `filename`, `quality`, `episode_number`.

`GET /api/downloads/{id}` возвращает ту же задачу. Когда `status` равен `ready`:

```http
POST /api/downloads/{id}/ticket
```

Ответ: `{"url": "/api/download/<билет>", "expires_in": 300}`.

`GET` этого URL с `Authorization` отдаёт MKV. `Range: bytes=…` поддерживается, ответ `206`. Фоновая `URLSession` должна поставить тот же заголовок на запрос файла. Билет живёт 5 минут: скачивание нужно начать до истечения. Продолжение после обрыва работает, пока билет ещё действителен.
