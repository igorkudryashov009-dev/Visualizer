# Contributing to IME

Спасибо за интерес к проекту IME. Ниже — как форкать, клонировать, именовать ветки и коммиты, проходить code review и добавлять новый жанр.

---

## Как форкать и клонировать

1. Сделайте fork репозитория в GitHub/GitLab.
2. Клонируйте свой fork:
   ```bash
   git clone https://github.com/YOUR_USER/ime.git && cd ime
   ```
3. Добавьте upstream (оригинальный репозиторий):
   ```bash
   git remote add upstream https://github.com/ORIGINAL_ORG/ime.git
   ```
4. Создайте ветку от актуального `main`/`master`: `git fetch upstream && git checkout -b feature/your-feature upstream/main`.

---

## Branch naming conventions

- `feature/short-description` — новая функциональность.
- `fix/short-description` — исправление бага.
- `docs/short-description` — только изменения документации.
- `refactor/short-description` — рефакторинг без изменения поведения.
- `chore/deps` — обновление зависимостей, конфигов и т.п.

Примеры: `feature/rotation-dashboard`, `fix/qg3-threshold-rock`, `docs/api-reference`.

---

## Commit message format

Формат: **тип(область): краткое описание** (до 72 символов). Опционально тело и footer.

**Типы:** `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`.

**Примеры:**

```
feat(tracks): add min_rs filter to list endpoint
fix(qg): correct QG3 threshold for indie_folk_jazz
docs: add api-reference.md with curl examples
test(transition): parametrize quint distance tests
chore(deps): bump fastapi to 0.115
```

Для конвенций в проекте можно использовать [Conventional Commits](https://www.conventionalcommits.org/).

---

## PR checklist

Перед отправкой Pull Request убедитесь:

- [ ] Ветка создана от актуального main/master и без лишних коммитов (rebase при необходимости).
- [ ] Добавлены или обновлены тесты для изменённой логики.
- [ ] Документация обновлена при изменении API или архитектуры (README, docs/, CHANGELOG).
- [ ] Линтеры и тесты проходят локально (`pytest tests/`, `ruff check`).
- [ ] Нет хардкода секретов и чувствительных данных.
- [ ] Описание PR кратко объясняет цель изменений и связь с задачей/issue.

После создания PR дождитесь прохождения CI и ревью. После одобрения maintainer выполнит merge.

---

## Как писать тесты

- **Unit-тесты:** в `ime/tests/unit/`. Используйте pytest, фикстуры для общих данных. Параметризация для проверки формул (например Transition Engine, QG пороги).
- **Integration-тесты:** в `ime/tests/integration/`. Проверка эндпоинтов API, пайплайн генерации, HLS (при наличии тестового клиента).
- **Запуск:** `pytest ime/tests/ -v`; с покрытием: `pytest ime/tests/ --cov=ime --cov-report=html`.

Подробнее: [docs/development.md](docs/development.md#3-запуск-тестов).

---

## Как добавить новый жанр пошагово

1. Добавить `GenreSpec` в `ime.genre_specs.GENRE_SPECS`.
2. Добавить порог QG3 в `ROTATION_THRESHOLDS` в `ime.services.ace.quality_gates.qg3_rotation`.
3. Обновить список жанров в ISE/Dashboard при необходимости.
4. Добавить unit-тесты для жанра (validation, QG3 порог).
5. Обновить API docs и CHANGELOG.

Полный checklist из 15 пунктов: [docs/development.md](docs/development.md#4-добавление-нового-жанра-checklist-15-пунктов).

---

## Contact

По вопросам контрибуции и архитектуры: создайте issue в репозитории или обратитесь к maintainers (контакты указаны в README или в описании организации).
