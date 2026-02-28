# Deployment

Staging и production развёртывание, rollback, масштабирование, резервное копирование БД и disaster recovery.

---

## 1. Staging deploy

1. **Артефакты:** образ API (Docker) или артефакт сборки; образ Worker (Celery); образ Dashboard (Next.js, статика); конфиги (env, secrets).
2. **Порядок:** БД миграции → Redis/Kafka (если используются) → API → Workers (generation, analytics, beat) → Dashboard (или статика за reverse proxy).
3. **Команды (пример для Kubernetes):**
   ```bash
   kubectl apply -f infra/k8s/staging/namespace.yaml
   kubectl apply -f infra/k8s/staging/configmap.yaml
   kubectl apply -f infra/k8s/staging/secrets.yaml
   kubectl apply -f infra/k8s/staging/db-migrations-job.yaml
   kubectl apply -f infra/k8s/staging/api-deployment.yaml
   kubectl apply -f infra/k8s/staging/worker-generation-deployment.yaml
   kubectl apply -f infra/k8s/staging/worker-beat-deployment.yaml
   kubectl apply -f infra/k8s/staging/dashboard-deployment.yaml
   kubectl apply -f infra/k8s/staging/services-ingress.yaml
   ```
4. **Проверка:** `curl https://staging-api.example.com/health/detailed`; проверить логи API и воркеров; один тестовый трек generate → status → report.

---

## 2. Production deploy и rollback

- **Deploy:** тот же порядок, что и для staging; обновление образов через теги (например `v0.1.0`). Rolling update с readiness/liveness для API и воркеров. Окно обслуживания при необходимости (maintenance window).
- **Rollback:**
  1. Откатить образы на предыдущую версию (например `kubectl set image deployment/ime-api api=registry/ime-api:previous-tag`).
  2. При откате миграций БД — выполнить down-миграции вручную (alembic downgrade) только если новая миграция уже применялась и ломает старый код.
  3. Проверить health и критические сценарии (generate, QG, stream).
  4. Сохранить логи и метрики инцидента для post-mortem.

---

## 3. Scaling guide

- **Когда добавлять worker-ноды:** при росте очереди Celery (generation, analytics), высокой задержке выполнения задач, метриках `celery_queue_length` выше порога.
- **Как:** увеличить replicas deployment worker-generation / worker-analytics; при необходимости отдельные очереди по приоритету (high/low). Добавление нод Redis при лимитах по памяти/соединениям.
- **GPU-ноды:** для тяжёлых ML (CLAP, Rotation Predictor) — выделенный deployment с nodeSelector/taint для GPU; масштабировать по загрузке inference и очереди predict/rotation.

Конфигурация очередей и лимитов — в переменных окружения и ConfigMap (Celery concurrency, prefetch, Redis connection pool).

---

## 4. Database backup и restore

- **Backup:** регулярные снапшоты PostgreSQL (ежедневно или по расписанию). Пример:
  ```bash
  pg_dump -h $DB_HOST -U $DB_USER -d $DB_NAME -Fc -f backup_$(date +%Y%m%d).dump
  ```
  Хранение в защищённом объектном хранилище (S3) с ротацией (например 30 дней).
- **Restore:** остановить приложение (API и воркеры), восстановить из dump:
  ```bash
  pg_restore -h $DB_HOST -U $DB_USER -d $DB_NAME --clean --if-exists backup_YYYYMMDD.dump
  ```
  Запустить приложение и проверить health и критические запросы.
- **Point-in-time recovery (PITR):** при включённой WAL-архивации PostgreSQL — восстановление на момент времени по инструкциям используемого облака/хостинга.

---

## 5. Disaster recovery план

1. **Классификация:** полный отказ региона/ДЦ, отказ БД, отказ очередей (Redis/Kafka), компрометация секретов.
2. **RTO/RPO:** целевое время восстановления (RTO) и целевая точка восстановления (RPO) согласовать с бизнесом (например RTO 4 ч, RPO 1 ч).
3. **Действия:**
   - Отказ БД: переключение на реплику или восстановление из последнего backup; обновление connection string в конфигурации; перезапуск API и воркеров.
   - Отказ Redis/Kafka: переключение на резервный кластер; при недоступности очередей — временное отключение генерации и уведомление мониторинга.
   - Компрометация секретов: ротация API ключей и паролей БД (см. runbook api-key-compromised.md); перевыпуск сертификатов при необходимости.
4. **Коммуникация:** оповещение команды и стейкхолдеров; post-mortem с обновлением runbooks и DR-процедур.
5. **Регулярные проверки:** периодические DR-учения (restore из backup на копии БД, проверка переключения).

Подробные пошаговые сценарии для конкретных инцидентов — в [docs/runbooks](runbooks/).
