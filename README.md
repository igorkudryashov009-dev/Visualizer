# IME — Infinite Music Engine

```
  ___ _____ __  __
 |_ _| ____|  \/  |   Infinite Music Engine
  | ||  _| | |\/| |   AI-powered composition, Quality Gates & streaming
  | || |___| |  | |
 |___|_____|_|  |_|   v0.1.0
```

[![CI](https://img.shields.io/badge/CI-passing-brightgreen)](./docs/development.md#ci)
[![Coverage](https://img.shields.io/badge/coverage-unit%20%2B%20integration-blue)](./docs/development.md#tests)
[![License](https://img.shields.io/badge/license-Proprietary-red)](./LICENSE)
[![Version](https://img.shields.io/badge/version-0.1.0-blue)](./CHANGELOG.md)

---

**IME** — платформа для автоматической генерации музыки с замкнутым циклом: от сбора ротационных метрик и ML-аналитики до AI-композиции, прохождения Quality Gates и доставки в бесконечный поток (ISE). Уникальность подхода — **пятиуровневая система Quality Gates** (акустика, структура, предсказание Rotation Score, соответствие жанру, копирайт) и **Transition Engine** с формулой скоринга по гармонии, темпу, энергии и новизне для плавного выбора следующего сегмента в стриме.

Система построена вокруг **RIE → ACE → ISE**: Rotation Intelligence Engine собирает метрики с платформ (Spotify, Apple, YouTube, TikTok/Socials), ML-ядро считает Rotation Score и Velocity Score по 87-мерному вектору признаков; AI Composition Engine генерирует треки по жанровым спецификациям (Rock TOP-10, Fusion TOP-100, Indie Folk+Jazz) и прогоняет их через Quality Gates; Infinite Stream Engine обслуживает пул сегментов, Transition Engine и HLS/streaming для конечного слушателя.

Все компоненты документированы, покрыты unit- и integration-тестами, готовы к развёртыванию в Docker/Kubernetes с отдельным Admin Dashboard на Next.js 15.

---

## Архитектура (высокоуровнево)

```mermaid
flowchart TB
    subgraph Data["1. Data Collection"]
        RIE[RIE — Rotation Intelligence]
        ETL[Rotation ETL / Celery]
        DB[(PostgreSQL)]
    end
    subgraph ML["2. ML / Analytics"]
        RS[Rotation Score]
        VS[Velocity Score]
        FV[87-dim Feature Vector]
    end
    subgraph ACE["3. AI Composition"]
        Genre[Genre Specs]
        Suno[ACE / Suno v5]
        QG[Quality Gates 1–5]
        DSP[DSP / Mastering]
    end
    subgraph ISE["4. Distribution & Streaming"]
        Pool[Segment Pool]
        TE[Transition Engine]
        HLS[HLS / Streaming]
    end
    RIE --> ETL --> DB
    DB --> RS
    RS --> FV --> VS
    Genre --> Suno --> QG --> DSP
    QG --> Pool
    Pool --> TE --> HLS
```

Подробнее: [docs/architecture.md](docs/architecture.md).

---

## Quick Start (10 шагов)

1. **Клонировать репозиторий**
   ```bash
   git clone <repo-url> ime && cd ime
   ```

2. **Проверить окружение**  
   Python 3.13, Node.js 20+, Docker 24+ (опционально). См. [docs/development.md](docs/development.md).

3. **Создать виртуальное окружение**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate   # Windows
   ```

4. **Установить зависимости**
   ```bash
   pip install -e "ime[dev]"
   ```

5. **Настроить переменные окружения**
   ```bash
   cp .env.example .env
   # Заполнить API_URL, DATABASE_URL, REDIS_URL при необходимости
   ```

6. **Запустить API (локально)**
   ```bash
   cd ime && uvicorn ime.router:app --reload --host 0.0.0.0 --port 8000
   ```
   Либо через главный роутер приложения (см. корневой `app.py` или `ime/router.py`).

7. **Проверить health**
   ```bash
   curl http://localhost:8000/health
   curl http://localhost:8000/health/detailed
   ```

8. **Запустить Admin Dashboard (опционально)**
   ```bash
   cd ime/apps/dashboard && npm install --legacy-peer-deps && npm run dev
   ```
   Открыть http://localhost:3001, ввести API ключ в Login.

9. **Создать API ключ** (если включён auth)  
   POST `/api/v1/auth/api-keys` с телом `{"name": "cli", "role": "admin"}` (требуется существующий admin ключ). Либо использовать тестовый ключ из конфига для разработки.

10. **Запустить генерацию трека**
    ```bash
    curl -X POST http://localhost:8000/api/v1/tracks/generate \
      -H "Content-Type: application/json" \
      -H "X-API-Key: YOUR_KEY" \
      -d '{"track_id": "first-track-1", "genre_key": "rock_top10"}'
    ```
    Далее: GET `/api/v1/tracks/first-track-1` и `/api/v1/tracks/first-track-1/status` для проверки статуса и метаданных.

Полная установка и добавление нового жанра: [docs/development.md](docs/development.md).

---

## Сервисы и URL

| Сервис | URL (по умолчанию) | Назначение |
|--------|--------------------|------------|
| API (FastAPI) | http://localhost:8000 | REST API, health, IME роуты, tracks, auth |
| Admin Dashboard | http://localhost:3001 | Next.js 15: дашборд, треки, пул, ротация, эксперименты, настройки |
| MkDocs (документация) | http://localhost:8001 | Локальный просмотр docs (docker-compose.docs.yml) |
| Prometheus metrics | http://localhost:8000/metrics | Метрики для мониторинга |
| Health (basic) | http://localhost:8000/health | Базовый healthcheck |
| Health (detailed) | http://localhost:8000/health/detailed | Статус DB, Redis, Kafka, S3 |

---

## Документация

| Документ | Описание |
|----------|----------|
| [Architecture](docs/architecture.md) | Пять слоёв системы, потоки данных, ключевые алгоритмы (Transition Engine, QG, Rotation Score) |
| [API Reference](docs/api-reference.md) | REST эндпоинты, curl, параметры, ответы, коды ошибок, webhooks |
| [Development](docs/development.md) | Окружение, установка, тесты, добавление жанра, code style, code review |
| [Deployment](docs/deployment.md) | Staging/Production, rollback, масштабирование, backup, disaster recovery |
| [Runbooks](docs/runbooks/) | High rotation alert, pool critically low, model degradation, copyright claim, API key compromised |
| [CONTRIBUTING](CONTRIBUTING.md) | Fork, ветки, коммиты, PR, тесты, контакты |
| [CHANGELOG](CHANGELOG.md) | История изменений и версия 0.1.0 |

Локальный просмотр всей документации в MkDocs: `docker-compose -f infra/docker/docker-compose.docs.yml up` → http://localhost:8001.
