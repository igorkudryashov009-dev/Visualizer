# Runbook: No Tracks Generated

**Alert:** `IMENoTracksGenerated`  
**Severity:** critical  
**Condition:** Zero tracks generated in the last 24 hours.

## Что делать

1. **Проверить Celery workers (generation)**
   - Поды воркеров очереди `generation` должны быть в состоянии Running:
   ```bash
   kubectl get pods -n ime-production -l component=worker-generation
   ```
   - Логи воркера: `kubectl logs -n ime-production deployment/worker-generation --tail=200`
   - Ожидать сообщения о получении задач и их выполнении. Если задач нет — проблема выше по потоку (beat или API).

2. **Проверить Celery Beat**
   - Beat планирует периодические задачи (в т.ч. replenish и др.). Убедиться, что под Beat запущен и не падает:
   ```bash
   kubectl get pods -n ime-production -l component=celery-beat
   kubectl logs -n ime-production deployment/celery-beat --tail=100
   ```

3. **Проверить очередь и брокер (Redis)**
   - Длина очереди `generation`: в Prometheus/Grafana — панель "Celery Queue Lengths", или через Flower (если развёрнут): `http://flower.ime.example.com`.
   - Подключение к Redis: проверить, что Redis доступен из подов воркеров и что ключи Celery не удалены.

4. **Проверить поступление задач**
   - Задачи генерации создаются через API (POST /api/v1/tracks/generate) или через replenish_segment_pool. Проверить:
   - Вызывается ли replenish (логи Beat, задача check_pool_levels).
   - Есть ли успешные вызовы API на создание треков (логи API, метрики запросов).

5. **Проверить пайплайн генерации (ACE)**
   - Генерация трека проходит через CompositionPipeline (Suno, Demucs, QG и т.д.). Проверить:
   - Доступность внешних API (Suno, и т.п.), квоты и ключи.
   - Логи пайплайна в БД (pipeline_steps) или в логгере: на каком шаге падают задачи (step 4 = suno_generate и т.д.).

6. **Запустить одну задачу вручную**
   - Отправить тестовую задачу в очередь generation через Celery или API и проследить по логам воркера и пайплайна до успеха или ошибки.

7. **Временные меры**
   - Перезапустить воркеры generation: `kubectl rollout restart deployment/worker-generation -n ime-production`
   - Перезапустить Beat: `kubectl rollout restart deployment/celery-beat -n ime-production` (осторожно: один инстанс Beat).

## Ссылки

- generate_track_task: `ime/apps/worker/tasks/generation_tasks.py`
- Composition Pipeline: `ime/services/ace/composition_pipeline.py`
- Celery Beat schedule: `ime/apps/worker/beat/schedule.py`
