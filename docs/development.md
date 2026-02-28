# Development

Требования к окружению, пошаговая установка, тесты, добавление нового жанра, code style и code review.

---

## 1. Требования к окружению

| Компонент | Версия | Примечание |
|-----------|--------|------------|
| Python | 3.13 | Рекомендуется; минимально 3.11+ |
| Docker | 24+ | Опционально для PostgreSQL, Redis, MkDocs |
| Node.js | 20+ | Для Admin Dashboard (Next.js 15) |
| GPU | Опционально | Для тяжёлых ML-моделей (CLAP, Rotation Predictor) |

Дополнительно: Git, виртуальное окружение (venv или uv).

---

## 2. Пошаговая установка (12 шагов)

1. **Клонировать репозиторий**
   ```bash
   git clone <repo-url> ime && cd ime
   ```

2. **Создать виртуальное окружение**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate   # Windows
   source .venv/bin/activate # Linux/macOS
   ```

3. **Установить зависимости в режиме разработки**
   ```bash
   pip install -e "ime[dev]"
   ```
   Либо из корня `ime`: `pip install -e ".[dev]"` если в `pyproject.toml` заданы optional dependencies.

4. **Скопировать и настроить переменные окружения**
   ```bash
   cp .env.example .env
   ```
   Заполнить при необходимости: `DATABASE_URL`, `REDIS_URL`, `KAFKA_BOOTSTRAP_SERVERS`, `API_URL`, `CORS_ORIGINS`.

5. **Поднять PostgreSQL и Redis (Docker, опционально)**
   ```bash
   docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=postgres postgres:16
   docker run -d -p 6379:6379 redis:7
   ```

6. **Применить миграции БД (если есть)**
   ```bash
   cd ime && alembic upgrade head
   ```
   Или создать таблицы вручную по схеме (ab_experiments, api_keys, webhook_logs и т.д.).

7. **Запустить API**
   ```bash
   cd ime && uvicorn ime.apps.api.main:app --reload --host 0.0.0.0 --port 8000
   ```
   Либо через точку входа приложения, указанную в проекте (например `app:app` из корня).

8. **Проверить health**
   ```bash
   curl http://localhost:8000/health
   curl http://localhost:8000/health/detailed
   ```

9. **Запустить тесты**
   ```bash
   cd ime && pytest tests/ -v
   ```

10. **Установить и запустить Admin Dashboard (опционально)**
    ```bash
    cd ime/apps/dashboard && npm install --legacy-peer-deps && npm run dev
    ```
    Открыть http://localhost:3001.

11. **Создать API ключ (если включён auth)**  
    POST `/auth/api-keys` с телом `{"name": "dev", "role": "admin"}` (требуется уже существующий admin ключ или отключённая проверка для локальной разработки).

12. **Запустить генерацию тестового трека**  
    POST `/api/v1/tracks/generate` с `{"track_id": "dev-001", "genre_key": "rock_top10"}` и заголовком `X-API-Key`.

---

## 3. Запуск тестов

- **Все тесты (unit + integration):**
  ```bash
  cd ime && pytest tests/ -v
  ```

- **Только unit:**
  ```bash
  pytest ime/tests/unit/ -v
  ```

- **Только integration:**
  ```bash
  pytest ime/tests/integration/ -v
  ```

- **С покрытием:**
  ```bash
  pytest ime/tests/ -v --cov=ime --cov-report=html
  ```

- **Конкретный файл или тест:**
  ```bash
  pytest ime/tests/unit/test_quality_gates.py -v
  pytest ime/tests/unit/test_transition_engine.py::test_compute_transition_params -v
  ```

CI: при наличии GitHub Actions / GitLab CI конфигурация обычно запускает `pytest tests/` и опционально линтеры (ruff, mypy). См. `.github/workflows` или `.gitlab-ci.yml`.

---

## 4. Добавление нового жанра (checklist, 15 пунктов)

1. Добавить константу жанра в `ime.genre_specs.GENRE_SPECS` (GenreSpec: name, bpm_min, bpm_max, lufs_min, lufs_max, structure, harmony_notes).
2. Обновить `ace_prompt_fragment(genre_key)` при необходимости (используется общий шаблон из spec).
3. Добавить порог QG3 в `ime.services.ace.quality_gates.qg3_rotation.ROTATION_THRESHOLDS` (RS threshold 0–1000).
4. Добавить жанр в Segment Pool / ISE конфиг (список жанров для пула и HLS).
5. Обновить Compatibility Matrix / квинтовый круг, если для жанра нужны особые тональности или темпы.
6. Добавить тесты в `ime/tests/unit/test_genre_validation.py` (get_genre, validate_track_against_genre, ace_prompt_fragment).
7. Добавить параметризованные тесты QG3 для нового жанра в `ime/tests/unit/test_quality_gates.py` (порог).
8. Обновить OpenAPI/документацию (описание genre_key в API reference).
9. Обновить Admin Dashboard: список жанров на странице генерации трека и в фильтрах.
10. Добавить E2E или интеграционный тест: генерация трека с новым genre_key и проверка статуса/QG.
11. Обновить runbooks и deployment docs при изменении порогов или политик пула.
12. Проверить, что Rotation ETL и аналитика учитывают новый жанр (метки, агрегаты).
13. Обновить CHANGELOG при релизе.
14. Code review: убедиться, что все точки входа (API, worker, ISE) знают о новом жанре.
15. После мержа: мониторинг метрик (pass rate QG, размер пула по жанру).

---

## 5. Code style и naming conventions

- **Python:** PEP 8, строки до 100–120 символов. Форматирование: Black или Ruff format.
- **Импорты:** порядок stdlib → third-party → local; isort или Ruff.
- **Имена:** snake_case для функций и переменных, PascalCase для классов. Константы UPPER_SNAKE.
- **Типизация:** аннотации типов для публичных функций и API (Pydantic для request/response).
- **Логирование:** structlog; события с ключевыми полями (track_id, genre_key, status), без секретов.
- **Docstrings:** краткое описание модуля/функции; для API — описание эндпоинта и кодов ошибок.
- **JavaScript/TypeScript (Dashboard):** соглашения Next.js/React; компоненты PascalCase, файлы kebab-case или PascalCase для страниц.

Линтеры: Ruff (Python), ESLint (Dashboard). Pre-commit при наличии: ruff check/format, pytest.

---

## 6. Процесс code review

- Ветки: feature/xxx, fix/xxx, docs/xxx. Ветка от актуального main/master.
- PR: описание изменений, ссылка на задачу; чеклист (тесты добавлены/обновлены, миграции при необходимости, CHANGELOG при релизовых изменениях).
- Ревьюер проверяет: соответствие архитектуре (слои RIE/ACE/ISE), отсутствие обхода Quality Gates, безопасность (нет хардкода секретов), тесты и документацию.
- После одобрения — мерж; при сломе CI — исправления в той же ветке.

Контакты для вопросов по разработке — см. [CONTRIBUTING.md](../CONTRIBUTING.md).
