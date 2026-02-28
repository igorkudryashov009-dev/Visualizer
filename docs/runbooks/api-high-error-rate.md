# Runbook: API High Error Rate

**Alert:** `IMEAPIHighErrorRate`  
**Severity:** critical  
**Condition:** 5xx error rate > 5% over last 5 minutes.

## Диагностика

1. **Определить тип ошибок**
   - В Grafana: дашборд IME Main → строка System Health → панель "API Requests/sec + Error Rate" и "Recent Errors" (Loki).
   - По логам приложения: `kubectl logs -n ime-production deployment/api --tail=500 | grep -E "5[0-9]{2}|error|Error"`

2. **Проверить зависимости**
   - **GET /health/detailed** — статус PostgreSQL, Redis, Kafka, S3. Если одна из зависимостей down, часть запросов будет отдавать 503.
   ```bash
   curl -s https://api.ime.example.com/health/detailed | jq .
   ```

3. **Типичные причины 5xx**
   - **503:** недоступность БД, Redis или внешних сервисов. Проверить подключения и лимиты соединений.
   - **500:** необработанное исключение в коде. По stack trace в логах найти эндпоинт и исправить или добавить обработку.
   - **502/504:** таймауты upstream (Gunicorn/Uvicorn), слишком долгие запросы. Увеличить таймауты или оптимизировать тяжёлые эндпоинты.

4. **Метрики**
   - Prometheus: `rate(http_requests_total{job="ime-api",status=~"5.."}[5m])` по path/endpoint — выявить самый «шумный» эндпоинт.
   - Проверить использование CPU/памяти подов API: возможно, не хватает ресурсов и падает OOMKilled.

5. **Действия**
   - Восстановить зависимость (перезапуск БД/Redis, смена узла) или включить fallback в коде.
   - При массовых 500: откатить последний деплой API: `kubectl rollout undo deployment/api -n ime-production`.
   - Временно увеличить replicas API для снижения нагрузки: `kubectl scale deployment/api -n ime-production --replicas=5`.

6. **После устранения**
   - Убедиться, что error rate упал ниже 5% и алерт разрешился. Проверить дашборд и логи.

## Ссылки

- API Health: `ime/apps/api/routers/health.py`
- IME API: `ime/apps/api/main.py`
