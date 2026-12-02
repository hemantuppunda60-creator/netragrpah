"""Generate synthetic persons CSV for NetraGraph development/testing (spec §15)."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path


def generate_persons_csv(out_path: Path, rows: int = 12) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "source_ref",
        "full_name",
        "aliases",
        "phones",
        "emails",
        "vehicles",
        "bank_accounts",
        "notes",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for i in range(1, rows + 1):
            writer.writerow(
                {
                    "source_ref": f"DEMO-P-{i:05d}",
                    "full_name": f"Demo Person {i:03d}",
                    "aliases": f"DP-{i:03d}",
                    "phones": f"+9190000{i:05d}",
                    "emails": f"demo{i:03d}@example.invalid",
                    "vehicles": f"MH00TEST{i:04d}",
                    "bank_accounts": f"DEMOACC{i:04d}",
                    "notes": "Synthetic demo person (fictional data)",
                }
            )
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic persons CSV.")
    parser.add_argument("--rows", type=int, default=12)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("devtools/fixtures/generated/persons.csv"),
    )
    args = parser.parse_args()
    path = generate_persons_csv(args.out, rows=args.rows)
    print(f"Generated {args.rows} synthetic persons -> {path}")


if __name__ == "__main__":
    main()
