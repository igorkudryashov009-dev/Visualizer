# Architecture

Описание пяти слоёв IME, потоков данных и ключевых алгоритмов.

---

## 1. Пять слоёв системы

### 1.1 Data Collection (Сбор данных)

- **Назначение:** сбор ротационных метрик с платформ (Spotify, Apple Music, YouTube, TikTok/Socials, Other), ETL в хранилище.
- **Компоненты:** Rotation ETL (Celery tasks), Kafka/очереди для событий, PostgreSQL для агрегатов.
- **Выход:** нормализованные метрики по трекам/сегментам для расчёта Rotation Score и Velocity Score.

### 1.2 ML / Analytics (Аналитика и ML)

- **Назначение:** расчёт Rotation Score (RS), Velocity Score (VS), формирование 87-мерного вектора признаков; целевой MAE предсказания RS ±6%.
- **Компоненты:** `ime.mathematical_core` (rotation_score, velocity_score_placeholder, build_feature_vector_87), возможная интеграция с MLflow для моделей.
- **Формула RS:** взвешенная сумма по платформам:
  - RS = Spotify×0.35 + Apple×0.25 + YouTube×0.20 + (TikTok+Socials+Other)×0.20 (TikTok 0.08, Socials 0.06, Other 0.06).

### 1.3 AI Composition (AI-композиция)

- **Назначение:** генерация треков по жанровым спецификациям (Rock TOP-10, Fusion TOP-100, Indie Folk+Jazz), промпты для Suno v5 / MusicGen / CLAP, прохождение Quality Gates 1–5, экспорт в DSP.
- **Компоненты:** Genre Specs (`ime.genre_specs`), ACE Composition Pipeline, Quality Gate Runner (QG1–QG5), DSP (loudness, mastering).
- **Выход:** треки с метаданными, прошедшие QG, готовые к попаданию в Segment Pool.

### 1.4 DSP / Export (Обработка и экспорт)

- **Назначение:** анализ громкости (LUFS), генерация отчётов для Quality Gate, финальный мастеринг, экспорт в WAV/MP3/FLAC, загрузка в MinIO/S3.
- **Компоненты:** `ime.services.dsp` (loudness analyzer, схемы отчётов), задачи загрузки в хранилище.

### 1.5 Distribution (Доставка и стриминг)

- **Назначение:** пул сегментов по жанрам, выбор следующего трека (Transition Engine), HLS/streaming для Infinite Stream Engine (ISE).
- **Компоненты:** Segment Pool Manager, Compatibility Matrix (квинтовый круг, темп, энергия), Listening Session, Transition Engine, HLS server.

---

## 2. Потоки данных (Data Flows)

### 2.1 Генерация трека (end-to-end)

```mermaid
sequenceDiagram
    participant Client
    participant API
    participant Pipeline
    participant ACE
    participant QG
    participant DSP
    participant Pool
    participant DB

    Client->>API: POST /api/v1/tracks/generate
    API->>DB: сохранить track_id, status=GENERATING
    API->>Pipeline: generate_track(track_id, genre_key)
    Pipeline->>ACE: запрос генерации (Suno/ACE)
    ACE->>ACE: генерация аудио + метаданные
    ACE->>DSP: анализ LUFS, отчёт
    ACE->>QG: QualityGateRunner.run_all(track)
    QG->>QG: QG1–QG5 (акустика, структура, RS, жанр, копирайт)
    QG-->>Pipeline: overall_passed, details
    Pipeline->>DB: обновить status, quality_gate_*, steps
    alt passed
        Pipeline->>Pool: add_segment (по жанру)
        Pipeline->>DB: status=PUBLISHED / READY
    else failed
        Pipeline->>DB: status=REJECTED
    end
    Pipeline-->>Client: webhook / polling
```

### 2.2 Сбор ротации и расчёт RS

```mermaid
flowchart LR
    subgraph Sources
        S1[Spotify]
        S2[Apple]
        S3[YouTube]
        S4[TikTok/Socials]
    end
    subgraph ETL
        ETLTask[Celery rotation_etl]
        DB[(PostgreSQL)]
    end
    subgraph ML
        RS[rotation_score]
        FV[feature_vector_87]
        VS[velocity_score]
    end
    S1 & S2 & S3 & S4 --> ETLTask --> DB
    DB --> RS
    DB --> FV --> VS
```

### 2.3 ISE streaming-сессия (выбор следующего сегмента)

```mermaid
sequenceDiagram
    participant Client
    participant HLS
    participant TE as Transition Engine
    participant Pool
    participant Session

    Client->>HLS: GET /stream/rock/playlist.m3u8
    HLS->>TE: select_next_segment(current, "rock")
    TE->>Pool: get_available_segments("rock")
    Pool-->>TE: candidates
    TE->>TE: score_candidate(current, c) для каждого
    TE->>TE: Top-3, веса [0.60, 0.30, 0.10]
    TE->>Session: record_play(segment_id)
    TE-->>HLS: next_segment
    HLS->>TE: compute_transition_params(current, next)
    TE-->>HLS: crossfade_ms, pitch_shift, time_stretch_ratio
    HLS-->>Client: сегмент + переход
```

---

## 3. Ключевые алгоритмы

### 3.1 Transition Engine — формула скоринга

Выбор кандидата для следующего сегмента в стриме:

- **score** = harmonic×0.35 + tempo×0.30 + energy×0.20 + novelty×0.15 + rs_bonus (cap 0.10).
- **harmonic:** `max(0, 1 - dist/6)` по квинтовому кругу (dist — расстояние между тональностями).
- **tempo:** `max(0, 1 - |curr_bpm - cand_bpm| / curr_bpm / 0.20)` (допуск ~20%).
- **energy:** `max(0, 1 - |curr_energy - cand_energy| / 0.30)` (допуск 30%).
- **novelty:** `max(0, 1 - play_count*0.25)` по сессии (частые воспроизведения снижают score).
- **rs_bonus:** `(rotation_score / 1000) * 0.10`, не более 0.10.

Из кандидатов берётся Top-3 по score; финальный выбор — взвешенный случайный выбор с весами [0.60, 0.30, 0.10].

### 3.2 Quality Gate logic (QG 1–5)

- **QG1 (Acoustic):** проверка BPM/LUFS и базовых акустических параметров против жанровой спецификации.
- **QG2 (Structure):** длина трека, количество сегментов (минимальная длина для структуры).
- **QG3 (Rotation, CRITICAL):** предсказание RS по 87-мерному вектору; пороги по жанрам: Rock ≥ 650, Fusion ≥ 550, Indie Folk+Jazz ≥ 480 (шкала 0–1000). Провал QG3 → overall_passed = False.
- **QG4 (Genre):** соответствие жанру (BPM/LUFS/структура по genre spec).
- **QG5 (Copyright, CRITICAL):** проверка уникальности (хэши против каталога). Провал → overall_passed = False.

Общий результат: все CRITICAL гейты должны пройти; при провале любого из них трек не попадает в пул.

### 3.3 Rotation Score formula (RS)

- **Входы:** нормализованные метрики по платформам (0–1 или одна шкала).
- **Формула:**  
  `RS = 0.35*Spotify + 0.25*Apple + 0.20*YouTube + 0.08*TikTok + 0.06*Socials + 0.06*Other`
- **Выход:** значение в [0, 1] или масштабированное до 0–1000 для порогов QG3 и отображения в UI.
- Целевой MAE предсказания RS (при использовании в closed-loop): ±6%.

---

## 4. Связи между компонентами

| Слой | Входы | Выходы |
|------|--------|--------|
| Data Collection | API платформ, Kafka events | Агрегаты в PostgreSQL |
| ML/Analytics | Агрегаты, 87-dim vector | RS, VS, MAE target |
| AI Composition | genre_key, params_override | GeneratedTrack, QG results, asset URIs |
| DSP/Export | WAV/raw audio | LoudnessReport, master files, MinIO URIs |
| Distribution | Segment Pool, current segment, session | next_segment, TransitionParams, HLS chunks |

Схемы RIE→ACE и ACE→ISE (Pydantic) обеспечивают консистентность payload между движками; Quality Gates не обходятся при доставке в ISE.
