#!/usr/bin/env python3
"""Smoke test for the identify endpoint against a running server.

Posts /api/upload with each of the 10 fashion fixtures, clicks the center
of each, and records results.

Usage:
    python scripts/smoke_identify.py [--base-url http://localhost:8000]
"""

import argparse
import json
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


def parse_sse_events(text: str) -> list[dict]:
    events = []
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
                parsed = {"raw": data}
            events.append({"event": event_type, "data": parsed})
            event_type = None
            data = None
    return events


def run_smoke(base_url: str) -> list[dict]:
    results = []
    client = httpx.Client(timeout=120.0)

    for filename, click_x, click_y in FIXTURES:
        filepath = FIXTURE_DIR / filename
        if not filepath.exists():
            print(f"  SKIP {filename} (not found)")
            results.append({"fixture": filename, "status": "skipped"})
            continue

        print(f"\n--- {filename} ---")
        entry: dict = {"fixture": filename}

        # Upload
        t0 = time.time()
        try:
            with open(filepath, "rb") as f:
                resp = client.post(
                    f"{base_url}/api/upload",
                    files={"file": (filename, f, "image/jpeg")},
                )
            if resp.status_code != 200:
                print(f"  Upload failed: {resp.status_code}")
                entry["status"] = "upload_failed"
                results.append(entry)
                continue
            upload_data = resp.json()
            image_id = upload_data["imageId"]
            entry["image_id"] = image_id
            entry["upload_ms"] = round((time.time() - t0) * 1000)
        except Exception as exc:
            print(f"  Upload error: {exc}")
            entry["status"] = "upload_error"
            results.append(entry)
            continue

        # Identify
        t1 = time.time()
        try:
            resp = client.post(
                f"{base_url}/api/identify",
                json={"imageId": image_id, "click": {"x": click_x, "y": click_y}},
                headers={"Accept": "text/event-stream"},
            )
            entry["identify_ms"] = round((time.time() - t1) * 1000)
            events = parse_sse_events(resp.text)
            entry["events"] = [e["event"] for e in events]

            # Extract identified item
            identified = next((e for e in events if e["event"] == "identified"), None)
            if identified:
                entry["identified"] = identified["data"]

            # Extract products
            products = [e["data"] for e in events if e["event"] == "product"]
            entry["product_count"] = len(products)
            if products:
                entry["top_5_products"] = [
                    {
                        "title": p.get("title", ""),
                        "retailer": p.get("retailer_display", p.get("retailer", "")),
                        "score": p.get("score"),
                    }
                    for p in products[:5]
                ]

            # Check for no_item
            if any(e["event"] == "no_item" for e in events):
                entry["status"] = "no_item"
            elif any(e["event"] == "done" for e in events):
                entry["status"] = "done"
            elif any(e["event"] == "error" for e in events):
                entry["status"] = "error"
            else:
                entry["status"] = "incomplete"

        except Exception as exc:
            print(f"  Identify error: {exc}")
            entry["status"] = "identify_error"

        results.append(entry)
        print(f"  status: {entry.get('status')} | products: {entry.get('product_count', 0)}")

    client.close()
    return results


def main():
    parser = argparse.ArgumentParser(description="Smoke test for ShopTheLook identify endpoint")
    parser.add_argument("--base-url", default="http://localhost:8000", help="API base URL")
    args = parser.parse_args()

    print(f"Running smoke test against {args.base_url}")
    print(f"Fixtures: {FIXTURE_DIR}")

    results = run_smoke(args.base_url)

    # Write results
    output_dir = Path("docs/qa")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "smoke_results.json"
    with open(output_path, "w") as f:
        json.dump(results, f, indent=2)

    print(f"\nResults written to {output_path}")

    # Summary
    statuses = [r.get("status", "unknown") for r in results]
    print(f"\nSummary: {len(results)} fixtures")
    for status in set(statuses):
        print(f"  {status}: {statuses.count(status)}")


if __name__ == "__main__":
    main()
