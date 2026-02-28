# Безопасность UAIP Visualizer / IME API (PROMPT-21)

## Модель угроз

| Угроза | Описание | Меры защиты |
|--------|----------|-------------|
| **Злоупотребление API** | Массовые запросы, перебор ключей, DDoS-подобная нагрузка | Rate limiting по ключу и IP (SlowAPI + Redis), лимиты по эндпоинтам |
| **Компрометация ключей** | Утечка API ключа, использование украденного ключа | Формат ime_live_/ime_test_, bcrypt, ротация с grace period, аудит last_used_at |
| **Инъекции и некорректный ввод** | SQL injection, переполнение полей, невалидные ID | Middleware валидации (длина, паттерны, UUID), санитизация |
| **Сниффинг и кликджекинг** | XSS, MIME sniffing, встраивание в iframe | Security headers (CSP, X-Frame-Options, X-Content-Type-Options и др.) |
| **Несанкционированные действия** | Вызов методов без нужного скоупа | Проверка скоупов (check_scope), роли read/write/admin |
| **Отсутствие прослеживаемости** | Невозможность разбора инцидента | Аудит POST/PUT/DELETE в audit_logs (hash тела, не тело) |

## Меры защиты

- **Rate limiting**: POST `/tracks/generate` — 10/h на ключ, GET `/tracks/*` — 200/h, POST `/predict/rotation` — 50/h, GET `/stream/*` — без лимита. Заголовки `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`; при превышении — 429 с `{ error: "rate_limit_exceeded", retry_after, limit }`.
- **API ключи**: генерация `ime_live_*` / `ime_test_*` (32 символа), хранение только bcrypt-хеша в PostgreSQL, поиск по префиксу (первые 12 символов), проверка `is_active` и `expires_at`, обновление `last_used_at`.
- **Ротация ключей**: создание нового ключа с теми же скоупами, деактивация старого через 24 часа (grace period).
- **Валидация ввода**: ограничения длины (title ≤ 255, prompt ≤ 4096), проверка на SQL-подобные паттерны, валидный UUID для ID в path; при ошибке — 422 с детальным `detail`.
- **Security headers**: Content-Security-Policy (default-src 'self'), X-Content-Type-Options: nosniff, X-Frame-Options: DENY, X-XSS-Protection: 1; mode=block, Referrer-Policy: strict-origin-when-cross-origin, Permissions-Policy: geolocation=(), camera=(); в production — Strict-Transport-Security: max-age=31536000.
- **Аудит**: логирование POST/PUT/DELETE в таблицу `audit_logs` (timestamp, api_key_id, method, path, status_code, ip_address, user_agent, request_body_hash SHA256).

## Процедура ротации ключей

1. Инициатор (админ) вызывает ротацию по `key_id` (например через внутренний эндпоинт или скрипт).
2. Система создаёт новый ключ с теми же именем и скоупами, возвращает plain-text ключ **один раз**.
3. Старый ключ помечается к деактивации через 24 часа; до истечения grace period оба ключа действительны.
4. Клиент переводит интеграции на новый ключ и перестаёт использовать старый.
5. После истечения 24 часов старый ключ перестаёт проходить `validate_key`.

## Контакты при инцидентах безопасности

- **Ответственный за безопасность**: указать email/контакт (например security@example.com).
- **Эскалация**: при подтверждённой утечке ключа — немедленная ротация ключа и при необходимости отзыв через деактивацию; при подозрении на компрометацию — проверка `audit_logs` по `api_key_id` и IP.

## Схемы БД (PostgreSQL)

Скрипт для применения: `ime/scripts/init_security_schema.sql`  
Выполнить: `psql $DATABASE_URL -f ime/scripts/init_security_schema.sql`

### api_keys

```sql
CREATE TABLE IF NOT EXISTS api_keys (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    key_prefix      VARCHAR(12) NOT NULL UNIQUE,
    key_hash        TEXT NOT NULL,
    scopes          TEXT NOT NULL DEFAULT '',
    is_active       BOOLEAN NOT NULL DEFAULT true,
    expires_at      TIMESTAMPTZ,
    last_used_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deactivated_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_api_keys_key_prefix ON api_keys(key_prefix);
CREATE INDEX IF NOT EXISTS ix_api_keys_is_active ON api_keys(is_active);
```

### audit_logs

```sql
CREATE TABLE IF NOT EXISTS audit_logs (
    id                  BIGSERIAL PRIMARY KEY,
    timestamp           TIMESTAMPTZ NOT NULL DEFAULT now(),
    api_key_id           VARCHAR(12),
    method               VARCHAR(10) NOT NULL,
    path                 TEXT NOT NULL,
    status_code          SMALLINT NOT NULL,
    ip_address           INET,
    user_agent           VARCHAR(512),
    request_body_hash    VARCHAR(64)
);
CREATE INDEX IF NOT EXISTS ix_audit_logs_timestamp ON audit_logs(timestamp);
CREATE INDEX IF NOT EXISTS ix_audit_logs_api_key_id ON audit_logs(api_key_id);
```

## CI

- **bandit** `-r ime/ -ll`: Python SAST, падение при обнаружении проблем уровня high.
- **safety check** (после `pip install -e .`): проверка зависимостей на известные CVE; падение при high severity.
