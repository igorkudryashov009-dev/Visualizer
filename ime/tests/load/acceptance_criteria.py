"""
PROMPT-26: SLA проверки после нагрузочного теста. При несоответствии — детальный отчёт и exit(1).
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from pathlib import Path

# Критерии приёмки (normal_load и общие)
SLA_GET_TRACKS_P50_MS = 100
SLA_GET_TRACKS_P95_MS = 200
SLA_POST_PREDICT_P95_MS = 500
SLA_ERROR_RATE_PERCENT = 1.0
SLA_FIRST_SEGMENT_SEC = 2.0

# Имена запросов в Locust (name=)
NAME_GET_TRACKS = "GET /api/v1/tracks"
NAME_GET_TRACKS_DETAIL = "GET /api/v1/tracks/[id]"
NAME_POST_PREDICT = "POST /api/v1/predict/rotation"
NAME_GET_PLAYLIST = "GET /stream/[id]/playlist.m3u8"


def parse_stats_csv(csv_path: str) -> dict[str, dict]:
    """Парсинг Locust stats CSV: имя запроса -> {count, failures, median_ms, avg_ms, ...}."""
    result = {}
    path = Path(csv_path)
    if not path.exists():
        return result
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = row.get("Name", "").strip()
            if not name:
                continue
            try:
                result[name] = {
                    "count": int(row.get("Request Count", 0) or 0),
                    "failures": int(row.get("Failure Count", 0) or 0),
                    "median_ms": float(row.get("Median Response Time", 0) or 0),
                    "avg_ms": float(row.get("Average Response Time", 0) or 0),
                    "max_ms": float(row.get("Max Response Time", 0) or 0),
                }
            except (ValueError, TypeError):
                continue
    return result


def parse_html_report(html_path: str) -> dict[str, dict]:
    """Извлечь из HTML отчёта Locust таблицу статистики (percentiles)."""
    path = Path(html_path)
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8", errors="ignore")
    table_match = re.search(r'<table[^>]*class="[^"]*stats[^"]*"[^>]*>(.*?)</table>', text, re.DOTALL | re.I)
    if table_match:
        result = {}
        tbody = table_match.group(1)
        row_re = re.compile(
            r'<tr[^>]*>.*?<td[^>]*>([^<]+)</td>.*?<td[^>]*>([^<]+)</td>.*?<td[^>]*>([^<]+)</td>.*?<td[^>]*>([^<]+)</td>.*?<td[^>]*>([^<]+)</td>',
            re.DOTALL,
        )
        for m in row_re.finditer(tbody):
            name = m.group(1).strip()
            try:
                median_ms = float(m.group(2).replace(",", "."))
                p95_ms = float(m.group(4).replace(",", ".")) if len(m.groups()) >= 4 else None
                result[name] = {"median_ms": median_ms, "p95_ms": p95_ms}
            except (ValueError, IndexError):
                continue
        return result
    return {}


def load_first_segment_times(file_path: str | None) -> list[float]:
    """Загрузить времена до первого сегмента (одна величина на строку в секундах)."""
    if not file_path or not Path(file_path).exists():
        return []
    out = []
    with open(file_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(float(line))
                except ValueError:
                    pass
    return out


def _check_error_rate(stats: dict, scenario: str, error_rate_limit_override: float | None) -> list[str]:
    failures = []
    total_requests = sum(s.get("count", 0) for s in stats.values())
    total_failures = sum(s.get("failures", 0) for s in stats.values())
    if total_requests <= 0:
        return failures
    error_rate_pct = 100.0 * total_failures / total_requests
    if error_rate_limit_override is not None:
        if error_rate_pct > error_rate_limit_override:
            failures.append(
                f"Production gate: error rate {error_rate_pct:.2f}% > {error_rate_limit_override}%"
            )
    elif scenario in ("normal_load", "light_load") and error_rate_pct > SLA_ERROR_RATE_PERCENT:
        failures.append(
            f"SLA violation: error rate {error_rate_pct:.2f}% > {SLA_ERROR_RATE_PERCENT}%"
        )
    return failures


def check_sla(
    stats: dict[str, dict],
    scenario: str,
    first_segment_file: str | None = None,
    html_stats: dict[str, dict] | None = None,
    error_rate_limit_override: float | None = None,
) -> tuple[bool, list[str]]:
    """Проверить SLA. Возвращает (passed, list of failure messages)."""
    failures = []
    get_tracks_stats = stats.get(NAME_GET_TRACKS) or stats.get("GET /api/v1/tracks")
    post_predict_stats = stats.get(NAME_POST_PREDICT) or stats.get("POST /api/v1/predict/rotation")

    if get_tracks_stats:
        median = get_tracks_stats.get("median_ms") or get_tracks_stats.get("avg_ms")
        if median is not None and median > SLA_GET_TRACKS_P50_MS:
            failures.append(
                f"SLA violation: GET /api/v1/tracks p50 latency {median:.0f} ms > {SLA_GET_TRACKS_P50_MS} ms"
            )
    else:
        failures.append("SLA check skipped: no GET /api/v1/tracks in stats")

    if get_tracks_stats:
        p95 = None
        if html_stats and NAME_GET_TRACKS in html_stats:
            p95 = html_stats[NAME_GET_TRACKS].get("p95_ms")
        if p95 is None:
            p95 = get_tracks_stats.get("max_ms") or (get_tracks_stats.get("avg_ms", 0) * 1.5)
        if p95 is not None and p95 > SLA_GET_TRACKS_P95_MS:
            failures.append(
                f"SLA violation: GET /api/v1/tracks p95 latency {p95:.0f} ms > {SLA_GET_TRACKS_P95_MS} ms"
            )

    if post_predict_stats:
        p95_pred = None
        if html_stats and NAME_POST_PREDICT in html_stats:
            p95_pred = html_stats[NAME_POST_PREDICT].get("p95_ms")
        if p95_pred is None:
            p95_pred = post_predict_stats.get("max_ms") or (post_predict_stats.get("avg_ms", 0) * 1.5)
        if p95_pred is not None and p95_pred > SLA_POST_PREDICT_P95_MS:
            failures.append(
                f"SLA violation: POST /api/v1/predict/rotation p95 latency {p95_pred:.0f} ms > {SLA_POST_PREDICT_P95_MS} ms"
            )

    failures.extend(_check_error_rate(stats, scenario, error_rate_limit_override))

    if first_segment_file:
        times = load_first_segment_times(first_segment_file)
        if times and max(times) > SLA_FIRST_SEGMENT_SEC:
            failures.append(
                f"SLA violation: time to first segment {max(times):.2f} s > {SLA_FIRST_SEGMENT_SEC} s"
            )

    return (len(failures) == 0, failures)


def main() -> int:
    parser = argparse.ArgumentParser(description="SLA checks after Locust load test")
    parser.add_argument("--csv", default="", help="Path to Locust stats CSV (e.g. reports/load_stats.csv)")
    parser.add_argument("--html", default="", help="Path to Locust HTML report for percentiles")
    parser.add_argument("--scenario", default="normal_load", help="Scenario name for scenario-specific SLA")
    parser.add_argument("--first-segment-file", default="", help="File with time-to-first-segment values (one per line)")
    parser.add_argument("--error-rate-limit", type=float, default=None, help="Override error rate limit %% (e.g. 2.0 for production gate)")
    args = parser.parse_args()

    if not args.csv and not args.html:
        print("Provide at least --csv or --html")
        return 2

    stats = {}
    if args.csv:
        stats = parse_stats_csv(args.csv)
    html_stats = {}
    if args.html:
        html_stats = parse_html_report(args.html)
        if not stats and html_stats:
            for name, d in html_stats.items():
                stats[name] = {"median_ms": d.get("median_ms"), "avg_ms": d.get("median_ms")}

    first_segment_file = args.first_segment_file or os.environ.get("LOAD_FIRST_SEGMENT_FILE")
    passed, failures = check_sla(
        stats,
        args.scenario,
        first_segment_file=first_segment_file or None,
        html_stats=html_stats or None,
        error_rate_limit_override=args.error_rate_limit,
    )

    if passed:
        print("SLA checks passed.")
        return 0

    print("SLA CHECKS FAILED — blocking CI")
    print("-" * 50)
    for msg in failures:
        print(f"  • {msg}")
    print("-" * 50)
    if stats:
        print("Stats summary:")
        for name, d in stats.items():
            print(f"  {name}: median={d.get('median_ms')} ms, failures={d.get('failures')}, count={d.get('count')}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
