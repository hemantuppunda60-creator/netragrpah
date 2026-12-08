# NetraGraph User Guide (By Role)

## 1. Station Operator (`station_operator`)
- **Dashboard**: Registry KPIs (`kpi_registry`).
- **Registry**: Add people, phones, vehicles, bank accounts, emails; search by name or identifier; run the 5-step **Import Wizard** (upload CSV/XLSX, map columns, save reusable templates, inspect row-level error downloads).
- **Duplicate Queue**: Flag potential duplicates (never auto-merged without review).

## 2. Investigating Officer (`investigating_officer`)
- **Dashboard**: Case KPIs, active alerts, assigned cases, attention entities, flagged patterns, recent activity, crime types, assistant shortcut.
- **Cases & Evidence**: Create cases, upload PDF/DOCX/XLSX/CSV/images or paste text, view parsed evidence and provenance.
- **Graph & Dossier**: Explore the interactive case network (300-node display cap with list fallback), filter by entity/edge type, inspect node dossiers, find shortest paths, and resolve unresolved names against the Registry.
- **Insights & Finance**: Review attention scores (with explainable reasons), communities, dashed predicted links, structuring/pass-through financial flags, and call/transaction timelines.
- **Cross-Branch Alerts & Access**: View limited cross-branch match alerts (branch + entity type only), request time-limited case access, and collaborate once approved.
- **Summary, PDF & Assistant**: Generate grounded case summaries, export Case Summary PDFs, and query the scope-aware Assistant using supported intents.

## 3. Crime Analyst (`crime_analyst`)
- **Dashboard**: Cross-case KPIs, alerts, crimes over time, crime types, hotspot mini-map, attention people, flagged patterns, cases by status.
- **Trends & Hotspots**: Inspect monthly case series, linear forecast, category breakdown, and geographic hotspot clusters within scope.
- **Duplicate Review & Cross-Case Analysis**: Review/merge duplicate person records (audited) and compare cases.

## 4. Administrator (`administrator`)
- **Governance Only**: Manages organisation units, users, roles/permissions, settings, custom fields, dashboard layouts, import jobs, system health, and tamper-evident audit logs (`Verify integrity` + CSV export).
- **Privacy Guardrail**: Administrators **cannot** view case content, graphs, evidence, or summaries (`403 FORBIDDEN`).
