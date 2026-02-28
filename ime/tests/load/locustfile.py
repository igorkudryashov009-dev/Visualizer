"""
PROMPT-26: Load testing с Locust — IME API и ISE Streaming пользователи.
"""
from __future__ import annotations

import random
import time
from locust import HttpUser, task, between

# Базовый URL задаётся через --host или переменную LOCUST_HOST
API_HEADERS = {"X-API-Key": "dev-read-key"}
WRITE_HEADERS = {"X-API-Key": "dev-write-key"}
GENRES = ["rock", "pop", "electronic", "rock_top10"]


class IMEAPIUser(HttpUser):
    """Симуляция обычных API пользователей (weight=70)."""
    weight = 70
    wait_time = between(0.5, 3)

    def on_start(self):
        self.client.headers.update(API_HEADERS)

    @task(5)
    def get_track_list(self):
        """GET список треков с разными фильтрами."""
        params = {}
        if random.random() > 0.5:
            params["genre"] = random.choice(GENRES)
        if random.random() > 0.6:
            params["status"] = random.choice(["PENDING", "GENERATING", "PUBLISHED", "FAILED"])
        self.client.get(
            "/api/v1/tracks",
            params=params or None,
            name="GET /api/v1/tracks",
        )

    @task(4)
    def get_track_detail(self):
        """GET конкретного трека (по ID из списка или фиктивный)."""
        track_id = f"load-test-{random.randint(1, 100)}"
        self.client.get(
            f"/api/v1/tracks/{track_id}",
            name="GET /api/v1/tracks/[id]",
        )

    @task(2)
    def predict_rotation(self):
        """POST предсказание RS с рандомными features."""
        self.client.post(
            "/api/v1/predict/rotation",
            json={
                "track_id": f"load-{random.randint(1, 1000)}",
                "spotify": random.randint(0, 50),
                "apple": random.randint(0, 30),
                "youtube": random.randint(0, 100),
                "tiktok": random.randint(0, 80),
                "socials": random.randint(0, 20),
                "other": random.randint(0, 10),
            },
            name="POST /api/v1/predict/rotation",
        )

    @task(1)
    def submit_generation(self):
        """POST запрос на генерацию с низким приоритетом."""
        self.client.headers.update(WRITE_HEADERS)
        self.client.post(
            "/api/v1/tracks/generate",
            json={
                "track_id": f"load-gen-{int(time.time())}-{random.randint(1, 9999)}",
                "genre_key": random.choice(GENRES),
            },
            name="POST /api/v1/tracks/generate",
        )
        self.client.headers.update(API_HEADERS)


class IMEStreamingUser(HttpUser):
    """Симуляция слушателей ISE (weight=30): сессия, сегменты, feedback."""
    weight = 30
    wait_time = between(8, 12)

    @task
    def stream_session(self):
        """Создать сессию, загружать сегменты каждые ~10 сек, отправлять feedback (90% like, 10% skip)."""
        genre = random.choice(GENRES)
        with self.client.post(
            "/stream/sessions",
            json={"genre": genre, "user_id": None, "preferences": {}},
            name="POST /stream/sessions",
            catch_response=True,
        ) as resp:
            if resp.status_code != 200:
                return
            data = resp.json()
            session_id = data.get("session_id")
            if not session_id:
                return

        first_segment_time = None
        # Симулируем 3–5 «сегментов»: playlist → сегменты → feedback
        for step in range(random.randint(3, 5)):
            # Запрос плейлиста (даёт сегменты в ответе или кэш)
            with self.client.get(
                f"/stream/{session_id}/playlist.m3u8",
                name="GET /stream/[id]/playlist.m3u8",
                catch_response=True,
            ) as pl_resp:
                if pl_resp.status_code != 200:
                    break
                if first_segment_time is None:
                    first_segment_time = time.time()
                body = pl_resp.text or ""
                # Парсим segment_id из строк вида .../segments/XXX.ts
                segment_ids = []
                for line in body.splitlines():
                    if ".ts" in line and "/segments/" in line:
                        try:
                            seg_id = line.strip().split("/segments/")[-1].replace(".ts", "")
                            if seg_id:
                                segment_ids.append(seg_id)
                        except Exception:
                            pass

            # Загружаем до 2 сегментов
            for seg_id in segment_ids[:2]:
                self.client.get(
                    f"/stream/{session_id}/segments/{seg_id}.ts",
                    name="GET /stream/[id]/segments/[id].ts",
                )

            # Feedback: 90% like, 10% skip
            action = "like" if random.random() < 0.9 else "skip"
            segment_id = segment_ids[0] if segment_ids else f"seg_{step}"
            self.client.post(
                f"/stream/{session_id}/feedback",
                json={"action": action, "segment_id": segment_id, "position_sec": 5.0},
                name="POST /stream/[id]/feedback",
            )

            # Пауза между сегментами (реальный слушатель)
            if step < 4:
                time.sleep(random.uniform(8, 12))

        self.client.delete(
            f"/stream/{session_id}",
            name="DELETE /stream/[id]",
        )
