"""Trends, forecast, and geographic hotspots API (spec §9.10 & §11.10-11.11)."""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query
from sqlalchemy import text

from app.core.permissions import HOTSPOTS_VIEW, TRENDS_VIEW
from app.core.scoping import visible_cases_query
from app.core.settings_store import get_setting
from app.db.models.cases import CallRecord, Case, LocationEvent
from app.db.models.org import OrgUnit
from app.deps import CurrentUser, DbDep, require_permission

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _scoped_cases(
    db: DbDep,
    user: CurrentUser,
    *,
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    category: str | None = None,
    branch_id: str | None = None,
) -> list[Case]:
    if user.role == "administrator":
        q = db.query(Case).filter(Case.is_deleted.is_(False))
    else:
        q = visible_cases_query(db, user)
    cases = list(db.scalars(q).all() if user.role != "administrator" else q.all())

    cats = {c.strip() for c in category.split(",") if c.strip()} if category else None
    bid_uuid: uuid.UUID | None = None
    if branch_id:
        try:
            bid_uuid = uuid.UUID(branch_id)
        except ValueError:
            return []

    filtered: list[Case] = []
    for c in cases:
        dt = c.occurred_at or c.created_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        if from_ts and dt < (from_ts if from_ts.tzinfo else from_ts.replace(tzinfo=UTC)):
            continue
        if to_ts and dt > (to_ts if to_ts.tzinfo else to_ts.replace(tzinfo=UTC)):
            continue
        if cats and c.category not in cats:
            continue
        if bid_uuid and c.branch_id != bid_uuid:
            continue
        filtered.append(c)
    return filtered


def _compute_forecast(monthly_points: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute 3-month moving average + least-squares slope forecast (§11.10)."""
    if len(monthly_points) < 3:
        return {"enough_history": False, "expected_next_month": None, "next_period": None}

    counts = [float(p["count"]) for p in monthly_points[-12:]]
    n = len(counts)
    ma3 = sum(counts[-3:]) / 3.0
    x_mean = (n - 1) / 2.0
    y_mean = sum(counts) / n
    denom = sum((i - x_mean) ** 2 for i in range(n))
    slope = sum((i - x_mean) * (counts[i] - y_mean) for i in range(n)) / denom if denom > 0 else 0.0
    expected = max(0.0, round(ma3 + slope, 2))

    last_period = monthly_points[-1]["period"]
    year, month = map(int, last_period.split("-"))
    next_period = f"{year + 1:04d}-01" if month == 12 else f"{year:04d}-{month + 1:02d}"
    return {
        "enough_history": True,
        "expected_next_month": expected,
        "next_period": next_period,
        "label": "Indicative trend based on recorded cases, not a prediction about individuals",
    }


@router.get("/trends", dependencies=[require_permission(TRENDS_VIEW)])
def get_trends(
    current_user: CurrentUser,
    db: DbDep,
    from_ts: Annotated[datetime | None, Query(alias="from")] = None,
    to_ts: Annotated[datetime | None, Query(alias="to")] = None,
    group: str = Query("month", pattern="^(month|week)$"),
    category: str | None = Query(None),
    branch_id: str | None = Query(None),
) -> dict[str, Any]:
    cases = _scoped_cases(
        db, current_user, from_ts=from_ts, to_ts=to_ts, category=category, branch_id=branch_id
    )
    if not cases:
        return {
            "series": [],
            "by_category": [],
            "by_branch": [],
            "by_status": [],
            "day_hour_grid": [[0] * 24 for _ in range(7)],
            "forecast": {"enough_history": False, "expected_next_month": None, "next_period": None},
        }

    period_counts: dict[str, int] = defaultdict(int)
    monthly_counts: dict[str, int] = defaultdict(int)
    cat_counts: dict[str, int] = defaultdict(int)
    branch_counts: dict[uuid.UUID, int] = defaultdict(int)
    status_counts: dict[str, int] = defaultdict(int)
    day_hour: list[list[int]] = [[0] * 24 for _ in range(7)]

    for c in cases:
        dt = (c.occurred_at or c.created_at).astimezone(UTC)
        if group == "week":
            iso_yr, iso_wk, _ = dt.isocalendar()
            pkey = f"{iso_yr:04d}-W{iso_wk:02d}"
        else:
            pkey = dt.strftime("%Y-%m")
        period_counts[pkey] += 1
        monthly_counts[dt.strftime("%Y-%m")] += 1
        cat_counts[c.category] += 1
        branch_counts[c.branch_id] += 1
        status_counts[c.status] += 1
        day_hour[dt.weekday()][dt.hour] += 1

    cat_labels = {
        str(r[0]): str(r[1])
        for r in db.execute(
            text("SELECT value, label FROM option_lists WHERE list_key = 'crime_category'")
        ).fetchall()
    }
    status_labels = {
        str(r[0]): str(r[1])
        for r in db.execute(
            text("SELECT value, label FROM option_lists WHERE list_key = 'case_status'")
        ).fetchall()
    }
    branch_names = {
        ou.id: ou.name
        for ou in db.query(OrgUnit).filter(OrgUnit.id.in_(list(branch_counts.keys()))).all()
    }

    series = [{"period": k, "count": period_counts[k]} for k in sorted(period_counts.keys())]
    monthly_series = [
        {"period": k, "count": monthly_counts[k]} for k in sorted(monthly_counts.keys())
    ]

    return {
        "series": series,
        "by_category": [
            {"category": k, "label": cat_labels.get(k, k), "count": v}
            for k, v in sorted(cat_counts.items(), key=lambda x: -x[1])
        ],
        "by_branch": [
            {"branch_id": str(bid), "name": branch_names.get(bid, "Branch"), "count": cnt}
            for bid, cnt in sorted(branch_counts.items(), key=lambda x: -x[1])
        ],
        "by_status": [
            {"status": k, "label": status_labels.get(k, k), "count": v}
            for k, v in sorted(status_counts.items())
        ],
        "day_hour_grid": day_hour,
        "forecast": _compute_forecast(monthly_series),
    }


@router.get("/hotspots", dependencies=[require_permission(HOTSPOTS_VIEW)])
def get_hotspots(
    current_user: CurrentUser,
    db: DbDep,
    from_ts: Annotated[datetime | None, Query(alias="from")] = None,
    to_ts: Annotated[datetime | None, Query(alias="to")] = None,
    category: str | None = Query(None),
    grid_km: float | None = Query(None, ge=0.5, le=100.0),
) -> dict[str, Any]:
    cases = _scoped_cases(db, current_user, from_ts=from_ts, to_ts=to_ts, category=category)
    g_km = float(grid_km or get_setting("hotspots.grid_km", 5.0, db=db) or 5.0)
    win_days = int(get_setting("hotspots.window_days", 30, db=db) or 30)
    rising_ratio = float(get_setting("hotspots.rising_ratio", 1.5, db=db) or 1.5)

    now = datetime.now(UTC)
    recent_start = now - timedelta(days=win_days)
    prior_start = recent_start - timedelta(days=win_days)

    cells: dict[tuple[int, int], dict[str, Any]] = {}
    points: list[dict[str, Any]] = []
    area_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"count": 0, "recent": 0, "prior": 0}
    )
    unlocated = 0

    for c in cases:
        coord_pairs: list[tuple[float, float, str | None]] = []
        if c.lat is not None and c.lng is not None:
            coord_pairs.append((float(c.lat), float(c.lng), c.location_text))
        else:
            ev_coords = db.execute(
                text("""
                    SELECT DISTINCT ROUND(lat::numeric, 4) AS lat, ROUND(lng::numeric, 4) AS lng, tower_id AS lbl
                    FROM call_records
                    WHERE case_id = :cid AND lat IS NOT NULL AND lng IS NOT NULL
                    UNION
                    SELECT DISTINCT ROUND(lat::numeric, 4) AS lat, ROUND(lng::numeric, 4) AS lng, label AS lbl
                    FROM location_events
                    WHERE case_id = :cid AND lat IS NOT NULL AND lng IS NOT NULL
                    LIMIT 50
                """),
                {"cid": str(c.id)},
            ).fetchall()
            for r in ev_coords:
                coord_pairs.append((float(r[0]), float(r[1]), r[2] or c.location_text))

        if not coord_pairs:
            unlocated += 1
            continue

        for lat, lng, loc_lbl in coord_pairs:
            cy = math.floor(lat * 111.0 / g_km)
            cos_lat = max(0.1, math.cos(math.radians(lat)))
            cx = math.floor(lng * 111.32 * cos_lat / g_km)

            if (cy, cx) not in cells:
                c_lat = ((cy + 0.5) * g_km) / 111.0
                c_lng = ((cx + 0.5) * g_km) / (111.32 * cos_lat)
                cells[(cy, cx)] = {
                    "lat": round(c_lat, 5),
                    "lng": round(c_lng, 5),
                    "count": 0,
                    "recent": 0,
                    "prior": 0,
                }

            cell = cells[(cy, cx)]
            cell["count"] += 1
            dt = (c.occurred_at or c.created_at).astimezone(UTC)
            if dt >= recent_start:
                cell["recent"] += 1
            elif dt >= prior_start:
                cell["prior"] += 1

            area_label = (loc_lbl or f"{cell['lat']:.2f}, {cell['lng']:.2f}").strip()
            area_counts[area_label]["count"] += 1
            if dt >= recent_start:
                area_counts[area_label]["recent"] += 1
            elif dt >= prior_start:
                area_counts[area_label]["prior"] += 1

            pt: dict[str, Any] = {"lat": lat, "lng": lng, "category": c.category}
            if current_user.role != "administrator":
                pt["case_code"] = c.case_code
                pt["title"] = c.title
            points.append(pt)

    cells_out = []
    for cell in cells.values():
        ratio = round((cell["recent"] + 1) / (cell["prior"] + 1), 2)
        cells_out.append(
            {
                "lat": cell["lat"],
                "lng": cell["lng"],
                "count": cell["count"],
                "rising": ratio >= rising_ratio and cell["recent"] >= 3,
                "ratio": ratio,
            }
        )
    cells_out.sort(key=lambda x: -x["count"])

    top_areas = [
        {
            "label": lbl,
            "count": st["count"],
            "ratio": round((st["recent"] + 1) / (st["prior"] + 1), 2),
        }
        for lbl, st in sorted(area_counts.items(), key=lambda x: -x[1]["count"])[:10]
    ]

    return {
        "cells": cells_out,
        "top_areas": top_areas,
        "points": points,
        "unlocated": unlocated,
        "grid_km": g_km,
    }
