# NetraGraph Administrator Guide

## 1. First-Run Onboarding (§14.15)

On a fresh database, NetraGraph prints a one-time `SETUP_TOKEN` in the backend logs and opens `/setup`:

1. Enter the **Setup Token**, organisation name, and initial **Administrator** account (`officer_id`, full name, email, strong password).
2. Create the **Organisation Tree** (`State -> District -> Branch`) under **Admin -> Organisation**.
3. Create **Users** for each operational role (`station_operator`, `investigating_officer`, `crime_analyst`, `administrator`) under **Admin -> Users**.
4. Review **Permissions** under **Admin -> Permissions** (changes apply immediately without container restart; `administrator` cannot read case content).
5. Configure **Custom Fields & Option Lists** under **Admin -> Settings** and **Customise Dashboards** per role under **Admin -> Dashboards**.
6. Import initial **Registry** records using the 5-step CSV/XLSX Import Wizard.

## 2. Dynamic Settings Reference

Settings are stored in PostgreSQL (`system_settings`), audited in `system_settings_history`, and take effect without restarting containers:

| Key | Purpose | Default |
|---|---|---|
| `org.name` | Organisation display name & PDF header | `NetraGraph` |
| `case.default_status` | Default status for new cases | `open` |
| `case.default_sharing_level` | Default sharing (`private`/`branch`/`district`/`state`) | `branch` |
| `security.password_min_length` | Minimum user password length | `12` |
| `security.idle_timeout_minutes` | UI/session idle timeout | `30` |
| `analysis.attention_top_n` | Top attention entities highlighted | `10` |
| `finance.structuring_min_count` | Min sub-threshold deposits for structuring flag | `3` |
| `finance.structuring_window_hours` | Rolling window (hours) for structuring | `24` |
| `finance.structuring_threshold` | Reporting threshold amount | `50000` |
| `finance.passthrough_ratio` | Min outflow/inflow ratio for pass-through | `0.8` |
| `llm.enabled` | Enable optional local OpenAI-compatible LLM | `false` |
| `llm.base_url` | Local/private LLM endpoint URL | `""` |
| `llm.model` | Model identifier | `default` |
| `llm.timeout_seconds` | HTTP timeout for LLM calls | `30` |
| `storage.retention_days_removed_evidence` | Soft-delete retention window | `90` |
| `audit.retention_years` | Minimum audit log retention | `7` |

> **Important**: `llm.enabled = false` is fully supported; summaries use deterministic templates and the assistant uses safe intent templates.
