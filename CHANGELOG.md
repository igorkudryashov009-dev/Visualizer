# Changelog

All notable changes to the IME project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [0.1.0] — 2025-03-01

### Added

- **Data Collection & ML**
  - Rotation Score (RS) по 6 платформам: Spotify, Apple, YouTube, TikTok, Socials, Other с весами (0.35, 0.25, 0.20, 0.08, 0.06, 0.06).
  - Velocity Score (VS) по 87-мерному вектору признаков (placeholder с целевым MAE ±6%).
  - Эндпоинты `/api/ime/rotation-score`, `/api/ime/velocity-score`, `/api/ime/feature-vector-dim`.
  - Спецификации жанров (Rock TOP-10, Fusion TOP-100, Indie Folk+Jazz): BPM/LUFS, structure, harmony, ACE prompt fragments.
  - Эндпоинты `/api/ime/genre/{genre_key}`, `/api/ime/genre/{genre_key}/prompt-fragment`, `/api/ime/validate-track`.
  - RIE→ACE и ACE→ISE payload validation: `/api/ime/rie-to-ace`, `/api/ime/ace-to-ise`.

- **AI Composition & Quality Gates**
  - Quality Gate система (QG1–QG5): QG1 Acoustic, QG2 Structure, QG3 Rotation (CRITICAL), QG4 Genre, QG5 Copyright (CRITICAL).
  - Пороги RS по жанрам: Rock ≥650, Fusion ≥550, Indie Folk+Jazz ≥480 (шкала 0–1000).
  - Composition Pipeline с пошаговым логированием и интеграцией QG.
  - DSP: анализ громкости (LUFS), отчёты для Quality Gate.

- **Distribution & Streaming (ISE)**
  - Segment Pool Manager: пул сегментов по жанрам, min_quality_score, exclude_recent.
  - Compatibility Matrix: квинтовый круг, совместимость темпа (±20%) и энергии (±25%).
  - Transition Engine: формула скоринга (harmonic, tempo, energy, novelty, rs_bonus), Top-3 с весами [0.60, 0.30, 0.10], compute_transition_params (crossfade, pitch, time_stretch).
  - Listening Session: учёт воспроизведений и novelty.
  - HLS streaming: создание сессий, плейлисты, сегменты, feedback.

- **REST API**
  - Health: `/health`, `/health/detailed`, `/metrics` (Prometheus).
  - Auth: POST `/auth/api-keys` (создание ключей, роли read/write/admin).
  - Tracks: POST `/api/v1/tracks/generate`, GET `/api/v1/tracks`, GET/POST/DELETE по track_id, download, list, run Quality Gates.
  - Analytics: dashboard, track report (QG1–QG5), rotation history, POST `/api/v1/predict/rotation`.
  - Webhooks: logs, test, retry.
  - Experiments (A/B): list, create, get, results, evaluate, apply winner.
  - Rate limiting (SlowAPI): 10/h generate, 200/h tracks get, 50/h predict/rotation; заголовки X-RateLimit-*.

- **Security & Middleware**
  - API Key аутентификация (X-API-Key), роли и require_role.
  - Security headers, Audit log middleware, Input validator.
  - Rate limit exceeded handler (429, Retry-After).

- **Admin Dashboard (Next.js 15)**
  - App Router, TypeScript, Tailwind CSS, SWR.
  - Прокси /api/* и /health/* на FastAPI backend.
  - Страницы: Dashboard (метрики, последние треки, health, алерты), Tracks (таблица, фильтры, пагинация, Generate New Track), Tracks/generate (форма), Tracks/[id] (метаданные, wavesurfer.js, QG таблица, RS gauge, файлы, история, SHAP bar), Pool (прогресс по жанрам, Replenish, история), Rotation (график RS, chart positions), Experiments (список, создание, Apply Winner), Settings (API keys, config, version/health).
  - Аутентификация: API ключ в localStorage, withAuth HOC, redirect на /login.
  - Запуск на порту 3001.

- **Documentation**
  - README: баннер, badges, описание, Mermaid архитектура, Quick Start (10 шагов), таблица сервисов.
  - docs/architecture.md: пять слоёв, data flows (Mermaid), алгоритмы (Transition Engine, QG, RS).
  - docs/api-reference.md: полная документация REST API, curl, коды ошибок, rate limits, webhook payloads.
  - docs/development.md: требования, установка (12 шагов), тесты, добавление жанра (15 пунктов), code style, code review.
  - docs/deployment.md: staging/production deploy, rollback, scaling, backup, disaster recovery.
  - docs/runbooks: high-rotation-alert, pool-critically-low, model-degradation, copyright-claim, api-key-compromised.
  - CONTRIBUTING.md: fork, ветки, коммиты, PR checklist, тесты, новый жанр, контакты.
  - CHANGELOG.md (этот файл).
  - MkDocs конфигурация (material, search, git-dates) и docker-compose.docs.yml для просмотра docs на порту 8001.

- **Tests**
  - Unit: test_quality_gates, test_transition_engine, test_genre_validation, test_mastering, test_webhooks.
  - Integration: test_api_endpoints, test_composition_pipeline, test_full_pipeline, test_hls_streaming.

- **Infrastructure**
  - Docker Compose для воркеров (Celery), конфиги Grafana/Prometheus/Kubernetes (базовые).
  - docker-compose.docs.yml для MkDocs.

### Security

- API ключи хранятся в БД (API Key Store); полный ключ показывается только при создании.
- Секреты не логируются; конфиг в Settings без секретов.

---

[0.1.0]: https://github.com/example/ime/releases/tag/v0.1.0
