# Runbook: QG Pass Rate Low

**Alert:** `IMEQGPassRateLow`  
**Severity:** warning  
**Condition:** Quality Gate pass rate over last 2 hours < 60%.

## Что делать

1. **Проверить последние провалы QG**
   - В Grafana: дашборд IME Main → строка Production Monitor → посмотреть логи/таблицы по проваленным трекам.
   - В БД: запрос к таблице шагов пайплайна или логов Quality Gates по статусу `failed` за последние 2 часа.

2. **Определить уровень провала (QG1–QG5)**
   - QG1 (acoustic), QG2 (structure), QG3 (rotation), QG4 (genre), QG5 (copyright). По логам или метрикам понять, какой gate чаще всего падает.

3. **Типичные причины**
   - **QG1/QG2:** изменение формата или качества сырого аудио от генератора (Suno/MusicGen). Проверить версию API и параметры генерации.
   - **QG3:** сдвиг распределения Rotation Score; проверить калибровку модели.
   - **QG4:** несоответствие жанру (теги, BPM, LUFS). Проверить genre_specs и входные теги.
   - **QG5:** срабатывание копирайт-детектора. Проверить пороги и лирику.

4. **Действия**
   - Временно ослабить пороги только при обоснованной необходимости и завести тикет на разбор.
   - Проверить деплой: не было ли недавнего обновления кода Quality Gates или моделей.
   - Запустить тесты Quality Gates локально/в CI на последних треках: `pytest ime/tests/unit/test_quality_gates.py -v`

5. **Эскалация**
   - Если провал массовый и связан с внешним API (генератор) — уведомить владельца пайплайна и рассмотреть откат или паузу генерации до выяснения.

## Ссылки

- Quality Gates: `ime/services/ace/quality_gates/`
- Gate Runner: `ime/services/ace/quality_gates/gate_runner.py`
