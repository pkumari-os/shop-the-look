#!/usr/bin/env python3
"""Measure identify latency across 10 fixture flows.

Runs 10 identify requests and prints P50/P95 for each stage and total.

Usage:
    python scripts/measure_identify.py [--base-url http://localhost:8000]
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import httpx


FIXTURE_DIR = Path(__file__).resolve().parents[1] / "server" / "tests" / "fixtures" / "fashion"
FIXTURES = [
    ("01_red_dress.jpg", 0.5, 0.5),
    ("02_denim_jacket.jpg", 0.5, 0.4),
    ("03_white_sneakers.jpg", 0.5, 0.7),
    ("04_chinos.jpg", 0.5, 0.5),
    ("05_houndstooth_blazer.jpg", 0.5, 0.4),
    ("06_paisley_scarf.jpg", 0.5, 0.3),
    ("07_leather_boots.jpg", 0.5, 0.6),
    ("08_background.jpg", 0.8, 0.3),
    ("09_logo_tee.jpg", 0.5, 0.4),
    ("10_corner_click.jpg", 0.1, 0.1),
]


def parse_sse_events(text: str) -> list[tuple[str, dict, float]]:
    """Parse SSE text, return (event_type, data, relative_time_ms) tuples."""
    events = []
    t0 = time.time()
    event_type = None
    data = None
    for line in text.split("\n"):
        if line.startswith("event: "):
            event_type = line[7:].strip()
        elif line.startswith("data: "):
            data = line[6:].strip()
        elif line == "" and event_type is not None:
            try:
                parsed = json.loads(data) if data else {}
            except json.JSONDecodeError:
                parsed = {}
            events.append((event_type, parsed, round((time.time() - t0) * 1000)))
            event_type = None
            data = None
    return events


def percentile(data: list[float], p: float) -> float:
    if not data:
        return 0.0
    sorted_data = sorted(data)
    k = (len(sorted_data) - 1) * p / 100
    f = int(k)
    c = f + 1
    if c >= len(sorted_data):
        return sorted_data[f]
    return sorted_data[f] + (k - f) * (sorted_data[c] - sorted_data[f])


def main():
    parser = argparse.ArgumentParser(description="Measure identify latency")
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()

    client = httpx.Client(timeout=120.0)
    total_times: list[float] = []

    print(f"Measuring identify latency against {args.base_url}\n")

    for filename, click_x, click_y in FIXTURES:
        filepath = FIXTURE_DIR / filename
        if not filepath.exists():
            print(f"  SKIP {filename}")
            continue

        # Upload
        with open(filepath, "rb") as f:
            resp = client.post(
                f"{args.base_url}/api/upload",
                files={"file": (filename, f, "image/jpeg")},
            )
        if resp.status_code != 200:
            print(f"  {filename}: upload failed ({resp.status_code})")
            continue
        image_id = resp.json()["imageId"]

        # Identify
        t0 = time.time()
        resp = client.post(
            f"{args.base_url}/api/identify",
            json={"imageId": image_id, "click": {"x": click_x, "y": click_y}},
            headers={"Accept": "text/event-stream"},
        )
        total_ms = round((time.time() - t0) * 1000)
        total_times.append(total_ms)

        print(f"  {filename}: {total_ms}ms total")

    client.close()

    if total_times:
        print(f"\n--- Latency Summary ---")
        print(f"  Runs:  {len(total_times)}")
        print(f"  P50:   {percentile(total_times, 50):.0f}ms")
        print(f"  P95:   {percentile(total_times, 95):.0f}ms")
        print(f"  Min:   {min(total_times):.0f}ms")
        print(f"  Max:   {max(total_times):.0f}ms")


if __name__ == "__main__":
    main()
