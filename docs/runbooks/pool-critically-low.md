# Runbook: Pool Critically Low

**Alert:** `IMEPoolLevelCritical`  
**Severity:** critical  
**Condition:** Количество доступных сегментов по жанру ниже порога (например < 50) в течение более 5 минут.

## Что делать

1. **Проверить Celery workers**
   - Убедиться, что воркеры очередей `generation` и `analytics` запущены:
     ```bash
     kubectl get pods -n ime-production -l component=worker-generation
     kubectl get pods -n ime-production -l component=worker-analytics
     ```
   - Проверить логи:
     ```bash
     kubectl logs -n ime-production deployment/worker-generation --tail=100
     ```

2. **Запустить replenish вручную**
   - Вызвать задачу пополнения пула для пострадавшего жанра:
     ```bash
     kubectl exec -n ime-production deployment/worker-analytics -- \
       celery -A ime.apps.worker.celery_app call ime.apps.worker.tasks.pool_tasks.replenish_segment_pool \
       --kwargs='{"genre":"rock","count":20}'
     ```
   - Либо через API/админку (Dashboard → Pool → Replenish), если реализовано.

3. **Проверить Beat (check_pool_levels)**
   - Убедиться, что Celery Beat запущен и задача `check_pool_levels` выполняется по расписанию (например каждые 30 минут). Проверить логи `celery-beat`.

4. **Проверить источник сегментов**
   - Генерация треков (ACE/Suno) должна поставлять новые треки в пул. Проверить метрики `tracks_generated_total`, очереди `generation`, pass rate Quality Gates.

5. **Временная мера**
   - Увеличить количество реплик воркеров для ускорения replenish:
     ```bash
     kubectl scale deployment/worker-generation -n ime-production --replicas=3
     ```
   - После восстановления уровня пула — вернуть replicas к нормальному значению.

## Ссылки

- Segment Pool Manager: `ime/apps/ise/segment_pool/pool_manager.py`
- Replenish задача: `ime/apps/worker/tasks/pool_tasks.py`
- Dashboard Pool: Admin Dashboard → /pool
