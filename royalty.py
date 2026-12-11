"""Royalty computation: per-release splits, artist rates, advance recoupment.

Splits are computed in SQL. Recoupment uses the unrecouped balance at the start
of the selected period, so the same range always gives the same answer and the
figures reconcile with the lifetime ledger.
"""
from __future__ import annotations

from typing import Any

BREAKDOWN_SQL = """
WITH per_release_period AS (
    SELECT m.release_id, m.period, SUM(m.gross) AS gross
    FROM monthly m
    WHERE m.period <= :end
    GROUP BY m.release_id, m.period
),
rated AS (
    SELECT s.artist_id            AS artist_id,
           r.id                   AS release_id,
           s.share_pct            AS share_pct,
           p.period               AS period,
           p.gross * :net_factor
                   * COALESCE(r.royalty_rate, pa.royalty_rate, :default_rate)
                   * (s.share_pct / 100.0) AS amount
    FROM per_release_period p
    JOIN releases r        ON r.id = p.release_id
    JOIN artists  pa       ON pa.id = r.artist_id
    JOIN release_splits s  ON s.release_id = p.release_id
)
SELECT artist_id,
       release_id,
       share_pct,
       SUM(CASE WHEN period BETWEEN :start AND :end THEN amount ELSE 0 END) AS period_amount,
       SUM(CASE WHEN period < :start THEN amount ELSE 0 END)                 AS prior_amount
FROM rated
GROUP BY artist_id, release_id, share_pct
"""


def net_factor(distribution_fee_pct: float, fx: float) -> float:
    """Net receipts in the display currency per unit of gross USD."""
    return (1.0 - distribution_fee_pct / 100.0) * fx


def release_breakdown(
    conn,
    start: str,
    end: str,
    fx: float,
    distribution_fee_pct: float,
    default_rate: float,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        BREAKDOWN_SQL,
        {
            "start": start,
            "end": end,
            "net_factor": net_factor(distribution_fee_pct, fx),
            "default_rate": default_rate / 100.0,
        },
    ).fetchall()
    lookup = {
        r["id"]: r for r in conn.execute(
            "SELECT r.id, r.title, r.catalogue_no, r.format, r.release_date, r.royalty_rate, "
            "r.artist_id, a.name AS artist_name, a.royalty_rate AS artist_rate "
            "FROM releases r JOIN artists a ON a.id = r.artist_id"
        )
    }
    out = []
    for row in rows:
        release = lookup[row["release_id"]]
        if not release:
            continue
        rate = release["royalty_rate"] if release["royalty_rate"] is not None else (
            release["artist_rate"] if release["artist_rate"] is not None else default_rate / 100.0
        )
        out.append({
            "artist_id": row["artist_id"],
            "release_id": row["release_id"],
            "share_pct": row["share_pct"],
            "title": release["title"],
            "catalogue_no": release["catalogue_no"],
            "format": release["format"],
            "release_date": release["release_date"],
            "primary_artist": release["artist_name"],
            "rate": rate,
            "period_amount": row["period_amount"] or 0.0,
            "prior_amount": row["prior_amount"] or 0.0,
        })
    return out


def artist_totals(conn, breakdown: list[dict], disputed_ids: set[str]) -> list[dict[str, Any]]:
    """Aggregate the SQL breakdown per artist and apply recoupment."""
    artists = {
        r["id"]: dict(r) for r in conn.execute(
            "SELECT id, name, kind, city, royalty_rate, advance_total FROM artists ORDER BY name")
    }
    totals: dict[str, dict] = {}
    for item in breakdown:
        artist = artists[item["artist_id"]]
        entry = totals.setdefault(item["artist_id"], {
            "id": item["artist_id"],
            "name": artist["name"],
            "kind": artist["kind"],
            "city": artist["city"],
            "rate": artist["royalty_rate"],
            "advance": artist["advance_total"],
            "earned": 0.0,
            "prior_earned": 0.0,
            "releases": [],
        })
        entry["earned"] += item["period_amount"]
        entry["prior_earned"] += item["prior_amount"]
        if item["period_amount"] > 0 or item["prior_amount"] > 0:
            entry["releases"].append(item)

    rows = []
    for entry in totals.values():
        advance = entry["advance"]
        lifetime_before = entry["prior_earned"]
        balance_before = max(0.0, advance - lifetime_before)
        recoup = min(entry["earned"], balance_before) if advance > 0 else 0.0
        payable = entry["earned"] - recoup
        balance_after = max(0.0, balance_before - recoup)
        rows.append({
            **entry,
            "balance_before": balance_before,
            "recoup": recoup,
            "payable": payable,
            "balance_after": balance_after,
            "recouped_pct": (min(100.0, lifetime_before / advance * 100.0) if advance > 0 else 100.0),
            "status": "disputed" if entry["id"] in disputed_ids else (
                "recouping" if balance_after > 0 else "clear"),
            "disputed": entry["id"] in disputed_ids,
            "releases": sorted(entry["releases"], key=lambda r: r["period_amount"], reverse=True),
        })
    rows.sort(key=lambda r: r["earned"], reverse=True)
    return rows


def recoup_for(earned: float, prior_earned: float, advance: float) -> tuple[float, float, float]:
    """Return (recouped this period, payable, balance after). Pure, for tests."""
    if advance <= 0:
        return 0.0, earned, 0.0
    balance_before = max(0.0, advance - prior_earned)
    recoup = min(earned, balance_before)
    return recoup, earned - recoup, max(0.0, balance_before - recoup)
