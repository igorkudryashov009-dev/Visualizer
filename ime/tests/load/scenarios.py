"""
PROMPT-26: Наборы параметров сценариев нагрузочного тестирования.
Использование: --scenario light_load через скрипт или передача -u/-r/-t вручную.
"""
from __future__ import annotations

SCENARIOS = {
    "light_load": {
        "users": 10,
        "spawn_rate": 10 / 30,  # 10 users за 30 сек
        "ramp_up_sec": 30,
        "duration_sec": 5 * 60,  # 5 min
        "description": "Лёгкая нагрузка: 10 пользователей, 5 мин.",
    },
    "normal_load": {
        "users": 100,
        "spawn_rate": 100 / 60,
        "ramp_up_sec": 60,
        "duration_sec": 10 * 60,  # 10 min
        "description": "Нормальная нагрузка: 100 пользователей, 10 мин.",
    },
    "peak_load": {
        "users": 500,
        "spawn_rate": 500 / 120,
        "ramp_up_sec": 120,
        "duration_sec": 15 * 60,  # 15 min
        "description": "Пиковая нагрузка: 500 пользователей, 15 мин.",
    },
    "stress_test": {
        "users": 1000,
        "spawn_rate": 1000 / 30,
        "ramp_up_sec": 30,
        "duration_sec": None,  # до breaking point — запускать вручную с -t большое или без -t
        "description": "Стресс: 1000 пользователей, быстрый ramp up, до отказа.",
    },
    "spike_test": {
        "users": 500,
        "spawn_rate": 500 / 30,   # за 30 сек до 500
        "ramp_up_sec": 30,
        "duration_sec": 60,        # 1 мин на пике, затем останов
        "description": "Спайк 0→500→0 за 1 мин, проверка восстановления.",
    },
}


def get_scenario(name: str) -> dict:
    """Вернуть параметры сценария по имени."""
    if name not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {name}. Choose from: {list(SCENARIOS.keys())}")
    return SCENARIOS[name].copy()
