"""Generate synthetic Call Detail Records (CDR) CSV (spec §15)."""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path


def generate_cdr_csv(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Cluster A: phones 1..5, Cluster B: phones 6..10, Bridge: phone 11
    edges = [
        # Cluster A dense calls
        (1, 2, 180),
        (1, 3, 240),
        (1, 4, 95),
        (2, 3, 310),
        (2, 5, 140),
        (3, 4, 220),
        (4, 5, 165),
        # Cluster B dense calls
        (6, 7, 200),
        (6, 8, 175),
        (6, 9, 130),
        (7, 8, 290),
        (7, 10, 155),
        (8, 9, 210),
        (9, 10, 195),
        # Bridge connections (phone 11 connects both clusters)
        (11, 1, 420),
        (11, 2, 360),
        (11, 6, 405),
        (11, 7, 380),
        # Extra cross-neighbour link to surface predicted links
        (2, 6, 110),
    ]
    base_time = datetime(2026, 10, 1, 9, 0, 0, tzinfo=UTC)
    fieldnames = [
        "caller",
        "receiver",
        "started_at",
        "duration_seconds",
        "tower_id",
        "call_type",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        idx = 0
        for a, b, dur in edges:
            for repeat in range(2):
                ts = (base_time + timedelta(hours=idx * 3 + repeat)).isoformat()
                writer.writerow(
                    {
                        "caller": f"+9190000{a:05d}",
                        "receiver": f"+9190000{b:05d}",
                        "started_at": ts,
                        "duration_seconds": dur + repeat * 25,
                        "tower_id": f"DEMO-TOWER-{(a % 4) + 1:02d}",
                        "call_type": "voice",
                    }
                )
            idx += 1
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic CDR CSV.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("devtools/fixtures/generated/cdr.csv"),
    )
    args = parser.parse_args()
    path = generate_cdr_csv(args.out)
    print(f"Generated synthetic CDR -> {path}")


if __name__ == "__main__":
    main()
