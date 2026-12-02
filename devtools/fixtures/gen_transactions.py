"""Generate synthetic financial transactions CSV (spec §15)."""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path


def generate_transactions_csv(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    transfers = [
        (1, 2, 48000, "NEFT", "Demo transfer A1-A2"),
        (2, 3, 45500, "IMPS", "Demo transfer A2-A3"),
        (3, 11, 43000, "UPI", "Demo transfer A3-Bridge"),
        (11, 6, 41000, "NEFT", "Demo transfer Bridge-B1"),
        (6, 7, 39000, "IMPS", "Demo transfer B1-B2"),
        (7, 8, 37500, "UPI", "Demo transfer B2-B3"),
        (4, 1, 25000, "UPI", "Demo transfer A4-A1"),
        (9, 6, 28000, "NEFT", "Demo transfer B4-B1"),
        (10, 12, 19500, "UPI", "Demo transfer B5-P12"),
    ]
    base_time = datetime(2026, 10, 2, 11, 30, 0, tzinfo=UTC)
    fieldnames = [
        "txn_date",
        "from_account",
        "to_account",
        "amount",
        "channel",
        "narration",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for idx, (src, dst, amt, chan, narr) in enumerate(transfers):
            writer.writerow(
                {
                    "txn_date": (base_time + timedelta(hours=idx * 5)).strftime("%Y-%m-%d %H:%M:%S"),
                    "from_account": f"DEMOACC{src:04d}",
                    "to_account": f"DEMOACC{dst:04d}",
                    "amount": amt,
                    "channel": chan,
                    "narration": narr,
                }
            )
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic transactions CSV.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("devtools/fixtures/generated/transactions.csv"),
    )
    args = parser.parse_args()
    path = generate_transactions_csv(args.out)
    print(f"Generated synthetic transactions -> {path}")


if __name__ == "__main__":
    main()
