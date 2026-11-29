# Test-file generators (devtools/fixtures)

> **DEVELOPMENT ONLY** — this directory is never copied into any Docker image.

This directory contains scripts that generate realistic synthetic test data for
each milestone. Generated files are written to `devtools/fixtures/generated/`
(git-ignored) so the test suite can reference them without committing large
binary files.

## Planned generators (spec §15)

| Generator | Output | Used by |
|-----------|--------|---------|
| `gen_persons_csv.py` | 10 000-row persons CSV | M-3 import tests |
| `gen_complaint_pdf.py` | Synthetic PDF with named entities | M-4 / M-5 parser + extraction tests |
| `gen_cdr.py` | Call-detail records CSV | M-4 importer tests |
| `gen_transactions.py` | Financial transactions CSV | M-7 finance detector tests |
| `gen_graph_case.py` | Pre-built case fixture (500 nodes, 2 000 edges) | M-5 / M-6 algorithm tests |

## Running a generator

```bash
# From the repo root:
python devtools/fixtures/gen_persons_csv.py --rows 10000 --out devtools/fixtures/generated/persons.csv
```

Generators are added during the milestones that need them (see §17).
