# API Reference

Полная документация REST API IME: эндпоинты, параметры, ответы, коды ошибок, rate limits и webhook payloads.

---

## Базовый URL и аутентификация

- **Base URL:** `http://localhost:8000` (или значение `API_URL` в окружении).
- **Аутентификация:** заголовок `X-API-Key: <key>`. Роли: `read`, `write`, `admin`. Для создания API ключей и части записей требуется `write` или `admin`.
- **Content-Type:** `application/json` для тел запросов.

---

## Health

### GET /health

Базовый healthcheck.

**Ответ:** `200 OK`

```json
{"status": "ok", "service": "uaip-api"}
```

**Пример:**
```bash
curl -s http://localhost:8000/health
```

---

### GET /health/detailed

Статус всех зависимостей: DB, Redis, Kafka, S3.

**Ответ:** `200 OK`

```json
{
  "status": "ok",
  "dependencies": {
    "database": {"status": "ok"},
    "redis": {"status": "ok"},
    "kafka": {"status": "disabled"},
    "s3": {"status": "disabled", "message": "Not configured"}
  }
}
```

Возможные значения `status`: `ok`, `disabled`, `error`. При `error` в объекте может быть поле `message`.

**Пример:**
```bash
curl -s http://localhost:8000/health/detailed
```

---

### GET /metrics

Метрики Prometheus (text/plain). Без аутентификации.

**Пример:**
```bash
curl -s http://localhost:8000/metrics
```

---

## Auth

### POST /auth/api-keys

Создание нового API ключа. **Только роль `admin`.**

**Тело запроса:**

| Поле | Тип | Обязательное | Описание |
|------|-----|--------------|----------|
| name | string | да | Имя ключа (1–128 символов) |
| role | string | нет | `read` (default), `write`, `admin` |

**Пример:**
```bash
curl -X POST http://localhost:8000/auth/api-keys \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_ADMIN_KEY" \
  -d '{"name": "dashboard", "role": "write"}'
```

**Ответ:** `200 OK`

```json
{
  "key_id": "uuid",
  "name": "dashboard",
  "role": "write",
  "api_key_prefix": "ime_xxxx",
  "api_key": "ime_full_key_show_once_only",
  "message": "Store the full API key securely; it will not be shown again."
}
```

**Коды ошибок:** `403` (не admin), `503` (API key store не настроен).

---

## Tracks

Префикс: `/api/v1/tracks`. Rate limit: см. раздел Rate Limits.

### POST /api/v1/tracks/generate

Запуск генерации трека.

**Тело запроса:**

| Поле | Тип | Обязательное | Описание |
|------|-----|--------------|----------|
| track_id | string | да | Уникальный идентификатор трека |
| genre_key | string | нет | `rock_top10`, `fusion_top100`, `indie_folk_jazz` (default: `rock_top10`) |
| priority | int | нет | Приоритет в очереди |
| params_override | object | нет | BPM, key, energy, theme и др. |
| auto_publish | bool | нет | Автопубликация после прохождения QG |
| release_date | string | нет | ISO date |
| webhook_url | string | нет | URL для уведомлений о статусе |

**Пример:**
```bash
curl -X POST http://localhost:8000/api/v1/tracks/generate \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_KEY" \
  -d '{"track_id": "gen-001", "genre_key": "rock_top10"}'
```

**Ответ:** `200 OK`

```json
{
  "track_id": "gen-001",
  "status": "GENERATING",
  "message": "Generation started"
}
```

**Коды ошибок:** `422` (нет track_id), `429` (rate limit). Требуется роль `write` или `admin`.

---

### GET /api/v1/tracks

Список треков с фильтрами.

**Query-параметры:**

| Параметр | Тип | Описание |
|----------|-----|----------|
| genre | string | Фильтр по жанру |
| status | string | Фильтр по статусу (PENDING, GENERATING, QUALITY_GATE, PUBLISHED, FAILED, REJECTED) |
| date_from | string | Дата от (ISO) |
| limit | int | Лимит (пагинация) |
| offset | int | Смещение |

**Ответ:** `200 OK`

```json
{
  "tracks": [
    {
      "id": "gen-001",
      "status": "PUBLISHED",
      "genre_key": "rock_top10",
      "audio_uri": "...",
      "master_uri": "...",
      "quality_gate_level": 5,
      "quality_gate_passed": true
    }
  ],
  "total": 1
}
```

---

### GET /api/v1/tracks/{track_id}

Метаданные трека.

**Ответ:** `200 OK` — объект трека (id, status, genre_key, audio_uri, master_uri, quality_gate_level, quality_gate_passed).  
**Коды ошибок:** `404` (Track not found).

**Пример:**
```bash
curl -s http://localhost:8000/api/v1/tracks/gen-001 -H "X-API-Key: YOUR_KEY"
```

---

### GET /api/v1/tracks/{track_id}/status

Статус выполнения (шаги пайплайна).

**Ответ:** `200 OK`

```json
{
  "track_id": "gen-001",
  "status": "QUALITY_GATE",
  "steps": [{"step": 1, "name": "request", "status": "completed"}, ...],
  "current_step": 7
}
```

---

### GET /api/v1/tracks/{track_id}/download/{format}

Ссылка на скачивание. Допустимые форматы: `wav`, `mp3`, `flac`.

**Ответ:** `200 OK`

```json
{
  "track_id": "gen-001",
  "format": "wav",
  "download_url": "https://..."
}
```

**Коды ошибок:** `422` (format не wav/mp3/flac), `404` (Track not found).

---

### DELETE /api/v1/tracks/{track_id}

Удаление трека. Роль `write` или `admin`.

**Ответ:** `200 OK` — `{"status": "deleted", "track_id": "..."}`.  
**Коды ошибок:** `404` (Track not found).

---

### POST /api/v1/tracks/{track_id}/qg/run

Принудительный перезапуск Quality Gates. Роль `write` или `admin`.

**Ответ:** `200 OK`

```json
{
  "track_id": "gen-001",
  "status": "QUALITY_GATE",
  "message": "Quality gates run triggered"
}
```

---

## Analytics

Префикс: `/api/v1`.

### GET /api/v1/analytics/dashboard

Общая статистика системы.

**Ответ:** `200 OK`

```json
{
  "tracks_total": 42,
  "by_status": {"GENERATING": 2, "PUBLISHED": 30, "FAILED": 5},
  "tracks_published": 30,
  "tracks_failed": 5
}
```

---

### GET /api/v1/analytics/tracks/{track_id}/report

Полный отчёт по Quality Gates (QG1–QG5).

**Ответ:** `200 OK`

```json
{
  "track_id": "gen-001",
  "qg1_acoustic": {"passed": true, "details": {}},
  "qg2_structure": {"passed": true, "details": {}},
  "qg3_rotation": {"passed": true, "details": {"raw_rs": 720, "threshold": 650}},
  "qg4_genre": {"passed": true, "details": {}},
  "qg5_copyright": {"passed": true, "details": {}},
  "overall_passed": true
}
```

---

### GET /api/v1/analytics/rotation/history

История предсказаний Rotation Score.

**Ответ:** `200 OK` — `{"history": [...], "total": N}`.

---

### POST /api/v1/predict/rotation

Предсказание RS по метрикам платформ (без создания трека). **Rate limit:** 50/hour.

**Тело запроса:** `spotify`, `apple`, `youtube`, `tiktok`, `socials`, `other` (числа 0–1).

**Пример:**
```bash
curl -X POST http://localhost:8000/api/v1/predict/rotation \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_KEY" \
  -d '{"spotify": 0.8, "apple": 0.6, "youtube": 0.5, "tiktok": 0.3, "socials": 0.2, "other": 0.1}'
```

**Ответ:** `200 OK` — `{"rotation_score": 0.65, "inputs": {...}}`.

---

## Webhooks

Префикс: `/api/v1/webhooks`.

### GET /api/v1/webhooks/logs

История отправок webhook. Query: `limit` (1–100, default 50), `offset` (default 0).

**Ответ:** `200 OK` — `{"logs": [...], "limit": 50, "offset": 0}`. Каждый log: id, url, event_type, status_code, success, elapsed_sec, attempt, error, created_at.

---

### POST /api/v1/webhooks/test

Отправить тестовый webhook. Тело: `{"url": "https://..."}`.

**Ответ:** `200 OK` — `{"log": {...}, "success": true/false}`.  
**Коды ошибок:** `422` (url required).

---

### POST /api/v1/webhooks/{log_id}/retry

Повторить неудавшуюся отправку по log_id.

**Ответ:** `200 OK` — `{"log": {...}, "success": true/false}`.  
**Коды ошибок:** `404` (Webhook log not found).

---

## Experiments (A/B)

Префикс: `/api/v1/experiments`.

### GET /api/v1/experiments

Список экспериментов.

**Ответ:** `200 OK` — `{"experiments": [{"id", "name", "status", "variant_a_params", "variant_b_params", "winner", ...}]}`.

---

### POST /api/v1/experiments

Создать эксперимент. Тело: `name`, `variable`, `variant_a_params`, `variant_b_params`, `genre`, `sample_size`.

**Ответ:** `200 OK` — объект созданного эксперимента.

---

### GET /api/v1/experiments/{exp_id}

Детали эксперимента.

**Ответ:** `200 OK` / `404`.

---

### GET /api/v1/experiments/{exp_id}/results

Результаты завершённого эксперимента.

**Ответ:** `200 OK` — результаты и метрики.

---

### POST /api/v1/experiments/{exp_id}/evaluate

Запустить оценку эксперимента.

**Ответ:** `200 OK`.

---

### POST /api/v1/experiments/{exp_id}/apply

Применить победителя (Apply Winner). Роль `write`/`admin`.

**Ответ:** `200 OK`.

---

## IME (математическое ядро и жанры)

Префикс: `/api/ime`. Эндпоинты для расчёта RS/VS, жанров и валидации RIE→ACE→ISE payload.

### POST /api/ime/rotation-score

Расчёт Rotation Score по метрикам платформ.

**Тело (RotationScoreInput):** `spotify`, `apple`, `youtube`, `tiktok`, `socials`, `other` (float 0–1).

**Ответ:** `200 OK`

```json
{"rs": 0.65, "mae_target": 0.06}
```

**Пример:**
```bash
curl -X POST http://localhost:8000/api/ime/rotation-score \
  -H "Content-Type: application/json" \
  -d '{"spotify": 0.8, "apple": 0.6, "youtube": 0.5, "tiktok": 0.3, "socials": 0.2, "other": 0.1}'
```

---

### POST /api/ime/velocity-score

Velocity Score по 87-мерному вектору признаков.

**Тело:** `{"feature_vector": {"values": [0.1, 0.2, ...]}}` — 87 floats.

**Ответ:** `200 OK` — `{"vs": 0.45}`.  
**Коды ошибок:** `422` (длина вектора не 87).

---

### GET /api/ime/genre/{genre_key}

Спецификация жанра. Ключи: `rock_top10`, `fusion_top100`, `indie_folk_jazz`.

**Ответ:** `200 OK` — `{"name", "bpm_range", "lufs_range", "structure", "harmony_notes"}`.  
**Коды ошибок:** `404` (Genre not found).

---

### GET /api/ime/genre/{genre_key}/prompt-fragment

ACE prompt fragment для генерации (Suno/MusicGen/CLAP).

**Ответ:** `200 OK` — `{"prompt_fragment": "..."}`.

---

### POST /api/ime/validate-track

Валидация BPM/LUFS против жанра. Query: `bpm`, `lufs`, `genre_key`.

**Ответ:** `200 OK` — `{"ok": true, "bpm_ok": true, "lufs_ok": true, "message": "OK", "genre": "..."}`.

---

### GET /api/ime/feature-vector-dim

Размерность вектора признаков.

**Ответ:** `200 OK` — `{"dim": 87}`.

---

### POST /api/ime/rie-to-ace

Echo/валидация RIE→ACE payload (feature_vector_87 length 87).

**Тело:** RIEToACEPayload (track_id, rotation_score, velocity_score, genre_key, feature_vector_87, metadata).

**Ответ:** `200 OK` — тот же payload.

---

### POST /api/ime/ace-to-ise

Echo/валидация ACE→ISE payload (Quality Gate level 1–5, passed, asset_uri).

**Тело:** ACEToISEPayload (track_id, prompt_used, genre_key, asset_uri, quality_gate_level, passed).

**Ответ:** `200 OK` — тот же payload.

---

## Коды ошибок

| Код | Значение |
|-----|----------|
| 400 | Bad Request — неверный формат запроса |
| 403 | Forbidden — недостаточно прав (роль) |
| 404 | Not Found — ресурс не найден (Track, Webhook log, Experiment, Genre) |
| 422 | Unprocessable Entity — ошибка валидации (Pydantic, отсутствующие поля) |
| 429 | Too Many Requests — превышен rate limit |
| 503 | Service Unavailable — зависимость недоступна (например, API key store) |

Тело ошибки (4xx/5xx): JSON с полем `detail` (строка или массив сообщений валидации).

**Пример 429:**
```json
{"error": "rate_limit_exceeded", "retry_after": 3600, "limit": 10}
```
Заголовок `Retry-After` в секундах.

---

## Rate limits

Лимиты задаются по ключу (X-API-Key или IP). Заголовки ответа: `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`.

| Эндпоинт | Лимит |
|----------|--------|
| POST /api/v1/tracks/generate | 10/hour |
| GET /api/v1/tracks, GET /api/v1/tracks/{id}, GET .../status, GET .../download/{format} | 200/hour |
| POST /api/v1/predict/rotation | 50/hour |

Остальные маршруты — без жёсткого лимита в документации (default от SlowAPI может быть пустым).

---

## Webhook payloads (исходящие)

IME может отправлять webhook при смене статуса трека (например, после прохождения Quality Gates). Пример тела:

```json
{
  "event": "track.quality_gate_completed",
  "track_id": "gen-001",
  "status": "PUBLISHED",
  "quality_gate_passed": true,
  "quality_gate_level": 5,
  "quality_gate_results": {
    "QG1_Acoustic": {"passed": true, "score": 0.9},
    "QG3_Rotation": {"passed": true, "details": {"raw_rs": 720, "threshold": 650}}
  },
  "timestamp": "2025-03-01T12:00:00Z"
}
```

Другие события: `track.generation_started`, `track.generation_failed`, `track.status_changed`. Формат может расширяться; получатель должен игнорировать неизвестные поля.
