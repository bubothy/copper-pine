"""Copper & Pine — server-rendered operations dashboard.

Run with:  uvicorn app:app
"""
from __future__ import annotations

import csv
import io
import os
import re
import secrets
import time
from pathlib import Path
from typing import Iterator
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

import charts
import core
import db
import royalty

BASE = Path(__file__).parent
THEME = os.environ.get("COPPER_PINE_SECRET", "copper-pine-local-dev-key")

app = FastAPI(title="Copper & Pine", docs_url=None, redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=THEME, max_age=60 * 60 * 12, same_site="lax")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

templates = Jinja2Templates(directory=str(BASE / "templates"))
templates.env.filters["money"] = lambda value, currency, decimals=0, sign=False: core.money(
    value or 0, currency, decimals=decimals, sign=sign)
templates.env.filters["num"] = core.num
templates.env.filters["pct"] = core.pct
templates.env.filters["short"] = core.short_num
templates.env.filters["day"] = core.day_label
templates.env.filters["day_month"] = core.day_month
templates.env.filters["month"] = core.month_label
templates.env.filters["bar_pct"] = charts.bar_width

db.ensure_seeded()

NAV = [
    ("/", "Overview", "overview"),
    ("/catalogue", "Catalogue", "catalogue"),
    ("/royalties", "Royalties", "royalties"),
    ("/ar", "A&R pipeline", "ar"),
    ("/press", "Press &amp; playlists", "press"),
    ("/data-quality", "Data quality", "data-quality"),
    ("/settings", "Settings", "settings"),
]

STAGES = [
    ("demo", "Demo"),
    ("interested", "Interested"),
    ("signed", "Signed"),
    ("declined", "Declined"),
]
SORTS = {
    "artist": "a.name",
    "title": "r.title",
    "format": "r.format",
    "release_date": "r.release_date",
    "streams": "streams",
    "revenue": "gross",
    "status": "r.status",
}
VIEWS = {
    "all": {"label": "All releases", "note": "Every delivery in the catalogue."},
    "live": {"label": "Live", "note": "Released and still earning."},
    "vinyl": {"label": "Vinyl", "note": "LP, 2xLP and 7-inch pressings."},
    "recent": {"label": "2026 releases", "note": "Everything released this calendar year."},
    "quiet": {"label": "Under 5k streams", "note": "Catalogue that may need another push."},
    "needs-isrc": {"label": "Needs ISRC", "note": "Held back by the import."},
}
ISRC = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}\d{7}$")


def get_db() -> Iterator:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def htmx(request: Request) -> bool:
    return request.headers.get("hx-request", "").lower() == "true"


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(24)
        request.session["csrf"] = token
    return token


def require_csrf(request: Request, token: str) -> None:
    expected = request.session.get("csrf")
    if not expected or not token or not secrets.compare_digest(expected, token):
        raise HTTPException(status_code=400, detail="Session expired. Reload the page and try again.")


def clean_url(request: Request, drop=("fail", "slow")) -> str:
    params = [(k, v) for k, v in request.query_params.multi_items() if k not in drop]
    query = urlencode(params)
    return f"{request.url.path}?{query}" if query else request.url.path


def query_string(request: Request, **overrides) -> str:
    params = list(request.query_params.multi_items())
    merged: dict[str, str] = {}
    for key, value in params:
        merged[key] = value
    for key, value in overrides.items():
        if value is None or value == "":
            merged.pop(key, None)
        else:
            merged[key] = str(value)
    return urlencode(list(merged.items()))


def context(request: Request, conn, **extra) -> dict:
    settings = db.read_settings(conn)
    currency = core.resolve_currency(request.query_params.get("currency") or settings["currency"])
    preset = request.query_params.get("range") or settings["default_range"]
    date_range = core.resolve_range(preset)
    data = {
        "request": request,
        "path": request.url.path,
        "nav": NAV,
        "settings": settings,
        "currency": currency,
        "currencies": core.CURRENCIES,
        "presets": core.PRESETS,
        "report": date_range,
        "views": VIEWS,
        "stages": STAGES,
        "today": core.TODAY,
        "csrf": csrf_token(request),
        "flash": request.session.pop("flash", None),
        "qs": lambda **kw: query_string(request, **kw),
        "query": dict(request.query_params),
        "is_htmx": htmx(request),
        "retry_url": clean_url(request),
        "pager_base": request.url.path + "?" + query_string(request),
    }
    data.update(extra)
    return data


def page(request: Request, name: str, data: dict, status_code: int = 200):
    return templates.TemplateResponse(request, name, data, status_code=status_code)


def maybe_forced_failure(request: Request, conn, region: str):
    if request.query_params.get("fail") not in ("1", "true"):
        if request.query_params.get("slow") in ("1", "true"):
            time.sleep(0.8)
        return None
    data = context(request, conn, region=region)
    if htmx(request):
        return page(request, "partials/error_inline.html", data)
    return page(request, "error.html", data)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    conn = db.connect()
    try:
        data = context(request, conn, status_code=exc.status_code, message=str(exc.detail))
    finally:
        conn.close()
    return templates.TemplateResponse(request, "error.html", data, status_code=exc.status_code)


# --------------------------------------------------------------------------- overview
def overview_payload(conn, date_range, currency, settings):
    fee = float(settings["distribution_fee"])
    net_factor = (1 - fee / 100.0) * currency["rate"]

    totals = conn.execute(
        "SELECT SUM(gross) AS gross, SUM(streams) AS streams FROM monthly WHERE period BETWEEN ? AND ?",
        (date_range["start"], date_range["end"]),
    ).fetchone()
    gross = totals["gross"] or 0.0
    streams = totals["streams"] or 0

    prev = conn.execute(
        "SELECT SUM(gross) AS gross, SUM(streams) AS streams FROM monthly WHERE period BETWEEN ? AND ?",
        (date_range["prev_start"], date_range["prev_end"]),
    ).fetchone()
    prev_gross = prev["gross"] or 0.0
    prev_streams = prev["streams"] or 0

    net = gross * net_factor
    prev_net = prev_gross * net_factor
    delta = net - prev_net
    delta_pct = (delta / prev_net * 100) if prev_net else 0.0

    platforms = [
        {
            "id": r["platform_id"],
            "name": r["name"],
            "streams": r["streams"],
            "net": r["gross"] * net_factor,
            "gross": r["gross"],
            "share": (r["streams"] / streams * 100) if streams else 0,
        }
        for r in conn.execute(
            "SELECT m.platform_id, p.name, SUM(m.gross) AS gross, SUM(m.streams) AS streams "
            "FROM monthly m JOIN platforms p ON p.id = m.platform_id "
            "WHERE m.period BETWEEN ? AND ? GROUP BY m.platform_id ORDER BY gross DESC",
            (date_range["start"], date_range["end"]),
        )
    ]
    top_platform = platforms[0]["name"] if platforms else "—"

    chart_start = core.shift_month(date_range["end"], -11)
    series_rows = conn.execute(
        "SELECT period, SUM(gross) AS gross, SUM(streams) AS streams FROM monthly "
        "WHERE period BETWEEN ? AND ? GROUP BY period ORDER BY period",
        (chart_start, date_range["end"]),
    ).fetchall()
    by_period = {r["period"]: r for r in series_rows}
    periods = [core.period_from_index(i) for i in range(
        core.month_index(chart_start), core.month_index(date_range["end"]) + 1)]
    values = [(by_period[p]["gross"] * net_factor) if p in by_period else 0.0 for p in periods]
    labels = [core.SHORT_MONTHS[int(p[5:]) - 1] for p in periods]
    chart = charts.line_chart(values, labels, width=660, height=206, pad_top=26, pad_bottom=24,
                              gutter=46)
    chart["first_label"] = labels[0] if labels else ""
    chart["last_label"] = labels[-1] if labels else ""
    chart["max"] = max(values) if values else 0

    movers = _movers(conn, date_range, "streams")
    movers_revenue = _movers(conn, date_range, "revenue")

    changes = conn.execute(
        "SELECT subject, kind, delta, unit, note FROM changes WHERE period = ? ORDER BY id LIMIT 8",
        (date_range["end"],),
    ).fetchall()

    headline = {
        "net": net,
        "gross": gross,
        "fee": gross - net,
        "streams": streams,
        "delta": delta,
        "delta_pct": delta_pct,
        "prev_net": prev_net,
        "prev_streams": prev_streams,
        "top_platform": top_platform,
    }
    sentence = _overview_sentence(headline, platforms, date_range, currency)
    return {
        "headline": headline,
        "platforms": platforms,
        "net_factor": net_factor,
        "fee_pct": fee,
        "chart": chart,
        "movers": movers,
        "movers_revenue": movers_revenue,
        "changes": changes,
        "sentence": sentence,
        "bar_max": max((p["net"] for p in platforms), default=0),
    }


def _movers(conn, date_range, metric):
    column = "gross" if metric == "revenue" else "streams"
    return conn.execute(
        f"WITH cur AS (SELECT release_id, SUM({column}) AS now FROM monthly "
        "WHERE period = :end GROUP BY release_id), "
        f"prev AS (SELECT release_id, SUM({column}) AS now FROM monthly "
        "WHERE period = :prev GROUP BY release_id) "
        "SELECT r.id, r.title, a.name AS artist, cur.now AS now, "
        "COALESCE(prev.now, 0) AS before, cur.now - COALESCE(prev.now, 0) AS delta "
        "FROM cur JOIN releases r ON r.id = cur.release_id JOIN artists a ON a.id = r.artist_id "
        "JOIN prev ON prev.release_id = cur.release_id "
        "ORDER BY delta DESC LIMIT 5",
        {"end": date_range["end"], "prev": date_range["prev_end"]},
    ).fetchall()


def _overview_sentence(headline, platforms, date_range, currency):
    period = "December 2026" if date_range["end"] == core.ANCHOR else date_range["label"]
    direction = "up" if headline["delta"] >= 0 else "down"
    money = core.money(headline["net"], currency)
    change = f"{direction} {currency['symbol']}{abs(headline['delta']):,.0f} ({abs(headline['delta_pct']):.1f}%)"
    if date_range["months"] == 1:
        if headline["delta"] >= 0:
            try:
                second = platforms[1]["name"]
            except IndexError:
                second = "the store"
            return (f"{period} net revenue is {money}, {change} on November. "
                    f"{headline['top_platform']} and {second} carried the month.")

        return (f"{period} net revenue is {money}, {change} on November. "
                f"A slower release calendar explains most of the fall.")
    return (f"{date_range['label']} net revenue is {money}, {change} against the previous "
            f"{date_range['months']} months. {date_range['months']} months contain "
            f"{headline['streams']:,} streams.")


@app.get("/", response_class=HTMLResponse)
def overview(request: Request, conn=Depends(get_db)):
    failed = maybe_forced_failure(request, conn, "overview")
    if failed:
        return failed
    data = context(request, conn)
    data.update(overview_payload(conn, data["report"], data["currency"], data["settings"]))
    data["metric"] = request.query_params.get("metric", "streams")
    if htmx(request) and request.query_params.get("region") == "movers":
        return page(request, "partials/overview_movers.html", data)
    return page(request, "overview.html", data)


# --------------------------------------------------------------------------- catalogue
def catalogue_query(conn, date_range, params):
    view = params.get("view", "all") if params.get("view") in VIEWS else "all"
    q = (params.get("q") or "").strip()
    artist = params.get("artist") or ""
    fmt = params.get("format") or ""
    status = params.get("status") or ""
    sort = params.get("sort") if params.get("sort") in SORTS else "streams"
    direction = "asc" if params.get("dir") == "asc" else "desc"

    clauses = []
    values: list = []
    if q:
        clauses.append("(r.title LIKE ? OR r.catalogue_no LIKE ? OR a.name LIKE ? OR r.isrc LIKE ?)")
        values += [f"%{q}%"] * 4
    if artist:
        clauses.append("r.artist_id = ?")
        values.append(artist)
    if fmt:
        clauses.append("r.format = ?")
        values.append(fmt)
    if status:
        clauses.append("r.status = ?")
        values.append(status)
    if view == "live":
        clauses.append("r.status = 'live'")
    elif view == "vinyl":
        clauses.append("r.format IN ('LP', '2xLP', '7\"')")
    elif view == "recent":
        clauses.append("r.release_date >= '2026-01-01'")
    elif view == "needs-isrc":
        clauses.append("r.isrc IS NULL")
    elif view == "quiet":
        clauses.append("COALESCE(SUM(m.streams), 0) < 5000")
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""

    base = (
        "SELECT r.id, r.catalogue_no, r.title, r.format, r.release_date, r.status, r.isrc, "
        "a.name AS artist, a.id AS artist_id, "
        "COALESCE(SUM(m.streams), 0) AS streams, COALESCE(SUM(m.gross), 0) AS gross, "
        "(SELECT COUNT(*) FROM issues i WHERE i.release_id = r.id AND i.resolved = 0) AS open_issues "
        "FROM releases r JOIN artists a ON a.id = r.artist_id "
        "LEFT JOIN monthly m ON m.release_id = r.id AND m.period BETWEEN ? AND ? "
        f"{where} GROUP BY r.id"
    )
    rows = conn.execute(
        base + f" ORDER BY {SORTS[sort]} {direction.upper()}, r.catalogue_no ASC",
        [date_range["start"], date_range["end"]] + values,
    ).fetchall()

    total = len(rows)
    per_page = 14
    try:
        page_no = max(1, int(params.get("page", 1)))
    except (TypeError, ValueError):
        page_no = 1
    pages = max(1, (total + per_page - 1) // per_page)
    page_no = min(page_no, pages)
    start = (page_no - 1) * per_page
    return {
        "rows": rows[start:start + per_page],
        "total": total,
        "page_no": page_no,
        "pages": pages,
        "per_page": per_page,
        "sort": sort,
        "dir": direction,
        "view": view,
        "view_note": VIEWS[view]["note"],
        "filters": {"q": q, "artist": artist, "format": fmt, "status": status},
        "offset": start,
    }


@app.get("/catalogue", response_class=HTMLResponse)
def catalogue(request: Request, conn=Depends(get_db)):
    failed = maybe_forced_failure(request, conn, "catalogue")
    if failed:
        return failed
    data = context(request, conn)
    data.update(catalogue_query(conn, data["report"], dict(request.query_params)))
    data["artists"] = conn.execute("SELECT id, name FROM artists ORDER BY name").fetchall()
    data["formats"] = [r["format"] for r in conn.execute(
        "SELECT format FROM releases GROUP BY format ORDER BY COUNT(*) DESC")]
    data["statuses"] = [r["status"] for r in conn.execute(
        "SELECT status FROM releases GROUP BY status ORDER BY COUNT(*) DESC")]
    if htmx(request):
        return page(request, "partials/catalogue_results.html", data)
    return page(request, "catalogue.html", data)


@app.get("/catalogue/{release_id}", response_class=HTMLResponse)
def release_detail(request: Request, release_id: str, conn=Depends(get_db)):
    failed = maybe_forced_failure(request, conn, "catalogue")
    if failed:
        return failed
    data = context(request, conn)
    release = conn.execute(
        "SELECT r.*, a.name AS artist, a.id AS artist_id, a.city, a.royalty_rate AS artist_rate "
        "FROM releases r JOIN artists a ON a.id = r.artist_id WHERE r.id = ?",
        (release_id,),
    ).fetchone()
    if not release:
        raise HTTPException(status_code=404, detail="No release with that catalogue number.")
    date_range = data["report"]
    fee = float(data["settings"]["distribution_fee"])
    net_factor = (1 - fee / 100.0) * data["currency"]["rate"]
    totals = conn.execute(
        "SELECT SUM(streams) AS streams, SUM(gross) AS gross FROM monthly "
        "WHERE release_id = ? AND period BETWEEN ? AND ?",
        (release_id, date_range["start"], date_range["end"]),
    ).fetchone()

    weeks = conn.execute(
        "SELECT week_start, streams FROM weekly WHERE release_id = ? ORDER BY week_start",
        (release_id,),
    ).fetchall()
    values = [w["streams"] for w in weeks]
    labels = [core.day_month(w["week_start"]) for w in weeks]
    chart = charts.line_chart(values, labels, width=900, height=210, pad_top=28, pad_bottom=28,
                              gutter=54)
    chart["max"] = max(values) if values else 0
    chart["min"] = min(values) if values else 0

    rate = release["royalty_rate"] if release["royalty_rate"] is not None else (
        release["artist_rate"] if release["artist_rate"] is not None else float(data["settings"]["default_artist_rate"]) / 100)
    splits = []
    for row in conn.execute(
        "SELECT s.artist_id, s.share_pct, a.name, a.royalty_rate FROM release_splits s "
        "JOIN artists a ON a.id = s.artist_id WHERE s.release_id = ? ORDER BY s.share_pct DESC",
        (release_id,),
    ):
        earned = (totals["gross"] or 0) * net_factor * rate * row["share_pct"] / 100.0
        splits.append({**dict(row), "earned": earned})

    release_issues = conn.execute(
        "SELECT id, kind, summary, resolved FROM issues WHERE release_id = ? ORDER BY resolved, id",
        (release_id,),
    ).fetchall()
    siblings = conn.execute(
        "SELECT id, title, catalogue_no, release_date FROM releases "
        "WHERE artist_id = ? AND id != ? ORDER BY release_date DESC LIMIT 4",
        (release["artist_id"], release_id),
    ).fetchall()
    data.update({
        "release": release,
        "totals": totals,
        "net": (totals["gross"] or 0) * net_factor,
        "rate": rate,
        "chart": chart,
        "splits": splits,
        "issues": release_issues,
        "siblings": siblings,
        "per_thousand": (((totals["gross"] or 0) / (totals["streams"] or 1)) * 1000) * (1 - fee / 100.0),
    })
    return page(request, "release.html", data)


# --------------------------------------------------------------------------- royalties
def royalty_payload(conn, date_range, currency, settings, params):
    fee = float(settings["distribution_fee"])
    default_rate = float(settings["default_artist_rate"])
    breakdown = royalty.release_breakdown(
        conn, date_range["start"], date_range["end"], currency["rate"], fee, default_rate)
    disputes = {r["artist_id"]: dict(r) for r in conn.execute(
        "SELECT artist_id, reason, raised_on FROM royalty_disputes WHERE period = ?",
        (date_range["end"],))}
    rows = royalty.artist_totals(conn, breakdown, set(disputes))
    for row in rows:
        row["dispute"] = disputes.get(row["id"])
        row["rate_display"] = row["rate"] if row["rate"] is not None else default_rate / 100.0

    q = (params.get("q") or "").strip().lower()
    status = params.get("status") or "all"
    if q:
        rows = [r for r in rows if q in r["name"].lower()]
    if status != "all":
        rows = [r for r in rows if r["status"] == status]

    totals = {
        "earned": sum(r["earned"] for r in rows),
        "recoup": sum(r["recoup"] for r in rows),
        "payable": sum(r["payable"] for r in rows),
        "advance": sum(r["advance"] for r in rows),
        "balance": sum(r["balance_after"] for r in rows),
    }
    return {
        "rows": rows,
        "totals": totals,
        "fee_pct": fee,
        "default_rate": default_rate,
        "filters": {"q": q, "status": status},
        "statuses": [
            ("all", "All artists"),
            ("clear", "Advance clear"),
            ("recouping", "Still recouping"),
            ("disputed", "Disputed"),
        ],
    }


@app.get("/royalties", response_class=HTMLResponse)
def royalties(request: Request, conn=Depends(get_db)):
    failed = maybe_forced_failure(request, conn, "royalties")
    if failed:
        return failed
    data = context(request, conn)
    data.update(royalty_payload(conn, data["report"], data["currency"], data["settings"],
                                dict(request.query_params)))
    data["csv_url"] = "/royalties.csv?" + query_string(request)
    if htmx(request):
        return page(request, "partials/royalties_table.html", data)
    return page(request, "royalties.html", data)


@app.get("/royalties.csv")
def royalties_csv(request: Request, conn=Depends(get_db)):
    settings = db.read_settings(conn)
    currency = core.resolve_currency(request.query_params.get("currency") or settings["currency"])
    date_range = core.resolve_range(request.query_params.get("range") or settings["default_range"])
    payload = royalty_payload(conn, date_range, currency, settings, dict(request.query_params))
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["artist", "rate_pct", "net_earnings", "unrecouped_at_start", "recouped",
                     "payable", "currency", "period_start", "period_end", "status"])
    for row in payload["rows"]:
        writer.writerow([
            row["name"], f"{row['rate_display'] * 100:.1f}", f"{row['earned']:.2f}",
            f"{row['balance_before']:.2f}", f"{row['recoup']:.2f}", f"{row['payable']:.2f}",
            currency["code"], date_range["start"], date_range["end"], row["status"],
        ])
    writer.writerow(["TOTAL", "", f"{payload['totals']['earned']:.2f}", "",
                     f"{payload['totals']['recoup']:.2f}", f"{payload['totals']['payable']:.2f}",
                     currency["code"], date_range["start"], date_range["end"], ""])
    filename = f"copper-pine-royalties-{date_range['start']}-{date_range['end']}.csv"
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/royalties/{artist_id}/dispute")
def toggle_dispute(
    request: Request,
    artist_id: str,
    action: str = Form(...),
    reason: str = Form(""),
    csrf: str = Form(""),
    next: str = Form("/royalties"),
    conn=Depends(get_db),
):
    require_csrf(request, csrf)
    settings = db.read_settings(conn)
    date_range = core.resolve_range(request.query_params.get("range") or settings["default_range"])
    artist = conn.execute("SELECT name FROM artists WHERE id = ?", (artist_id,)).fetchone()
    if not artist:
        raise HTTPException(status_code=404, detail="Unknown artist.")
    if action == "raise":
        conn.execute(
            "INSERT INTO royalty_disputes(artist_id, period, reason, raised_on) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(artist_id, period) DO UPDATE SET reason = excluded.reason",
            (artist_id, date_range["end"], (reason or "No reason given.").strip()[:240],
             core.TODAY.isoformat()),
        )
        request.session["flash"] = {"kind": "ok", "text": f"{artist['name']}'s statement is now disputed."}
    else:
        conn.execute("DELETE FROM royalty_disputes WHERE artist_id = ? AND period = ?",
                     (artist_id, date_range["end"]))
        request.session["flash"] = {"kind": "ok", "text": f"Dispute cleared for {artist['name']}."}
    conn.commit()
    target = next if next.startswith("/") and not next.startswith("//") else "/royalties"
    return RedirectResponse(target, status_code=303)


# --------------------------------------------------------------------------- A&R
def ar_payload(conn):
    artists = conn.execute(
        "SELECT * FROM ar_artists ORDER BY potential DESC, name").fetchall()
    notes_rows = conn.execute(
        "SELECT * FROM ar_notes ORDER BY day DESC, id DESC").fetchall()
    notes: dict[str, list] = {}
    for row in notes_rows:
        notes.setdefault(row["ar_id"], []).append(row)
    columns = []
    for key, label in STAGES:
        members = [a for a in artists if a["stage"] == key]
        columns.append({"key": key, "label": label, "members": members})
    return {"columns": columns, "notes": notes, "count": len(artists)}


@app.get("/ar", response_class=HTMLResponse)
def ar_board(request: Request, conn=Depends(get_db)):
    failed = maybe_forced_failure(request, conn, "ar")
    if failed:
        return failed
    data = context(request, conn)
    data.update(ar_payload(conn))
    if htmx(request):
        return page(request, "partials/ar_board.html", data)
    return page(request, "ar.html", data)


@app.post("/ar/{ar_id}/stage")
def ar_move(request: Request, ar_id: str, stage: str = Form(...), csrf: str = Form(""),
            conn=Depends(get_db)):
    require_csrf(request, csrf)
    valid = {key for key, _ in STAGES}
    artist = conn.execute("SELECT name, stage FROM ar_artists WHERE id = ?", (ar_id,)).fetchone()
    if not artist:
        raise HTTPException(status_code=404, detail="Unknown A&R artist.")
    if stage not in valid:
        raise HTTPException(status_code=400, detail="Unknown stage.")
    conn.execute("UPDATE ar_artists SET stage = ? WHERE id = ?", (stage, ar_id))
    conn.execute("INSERT INTO ar_notes(ar_id, day, author, body) VALUES (?, ?, ?, ?)",
                 (ar_id, core.TODAY.isoformat(), "Kate",
                  f"Moved to {stage}." if stage != artist["stage"] else "Stage unchanged."))
    conn.commit()
    request.session["flash"] = {"kind": "ok",
                                "text": f"{artist['name']} moved to {stage}."}
    if htmx(request):
        return page(request, "partials/ar_board.html", context(request, conn, **ar_payload(conn)))
    return RedirectResponse("/ar", status_code=303)


@app.post("/ar/{ar_id}/notes")
def ar_note(request: Request, ar_id: str, body: str = Form(""), author: str = Form("Kate"),
            csrf: str = Form(""), conn=Depends(get_db)):
    require_csrf(request, csrf)
    artist = conn.execute("SELECT name FROM ar_artists WHERE id = ?", (ar_id,)).fetchone()
    if not artist:
        raise HTTPException(status_code=404, detail="Unknown A&R artist.")
    text = body.strip()
    data = context(request, conn)
    error = None
    if len(text) < 4:
        error = "Write at least a few words before saving."
    else:
        conn.execute("INSERT INTO ar_notes(ar_id, day, author, body) VALUES (?, ?, ?, ?)",
                     (ar_id, core.TODAY.isoformat(), (author or "Kate").strip()[:40], text[:600]))
        conn.commit()
        request.session["flash"] = {"kind": "ok", "text": f"Note saved on {artist['name']}."}
    data.update({"ar_id": ar_id, "note_error": error, "draft": text})
    data["notes"] = {ar_id: conn.execute(
        "SELECT * FROM ar_notes WHERE ar_id = ? ORDER BY day DESC, id DESC", (ar_id,)).fetchall()}
    if htmx(request):
        return page(request, "partials/ar_notes.html", data)
    return RedirectResponse("/ar", status_code=303)


# --------------------------------------------------------------------------- press
@app.get("/press", response_class=HTMLResponse)
def press(request: Request, conn=Depends(get_db)):
    failed = maybe_forced_failure(request, conn, "press")
    if failed:
        return failed
    data = context(request, conn)
    kind = request.query_params.get("kind", "all")
    if kind not in ("all", "press", "playlist", "radio"):
        kind = "all"

    outlet_rows = conn.execute(
        "SELECT o.id, o.name, o.kind, o.country, "
        "SUM(CASE WHEN d.day >= :from THEN d.reach ELSE 0 END) AS reach_now, "
        "SUM(CASE WHEN d.day < :from THEN d.reach ELSE 0 END) AS reach_prev, "
        "MAX(d.day) AS last_day "
        "FROM outlets o LEFT JOIN outlet_daily d ON d.outlet_id = o.id "
        "GROUP BY o.id ORDER BY reach_now DESC",
        {"from": (core.TODAY - core.dt.timedelta(days=89)).isoformat()},
    ).fetchall()

    outlets = []
    for row in outlet_rows:
        daily = conn.execute(
            "SELECT day, reach FROM outlet_daily WHERE outlet_id = ? ORDER BY day", (row["id"],)
        ).fetchall()
        # Thirteen weekly means: a 90-day shape, not a scribble of daily noise.
        recent = [item["reach"] for item in daily][-91:]
        weekly = [sum(recent[i:i + 7]) / len(recent[i:i + 7])
                  for i in range(0, len(recent), 7)]
        spark = charts.sparkline(weekly)
        change = 0.0
        if row["reach_prev"]:
            change = (row["reach_now"] - row["reach_prev"]) / row["reach_prev"] * 100
        outlets.append({**dict(row), "spark": spark, "change": change,
                        "items": 0, "last": row["last_day"]})

    coverage = conn.execute(
        "SELECT c.*, o.name AS outlet, o.kind AS outlet_kind, a.name AS artist, r.title, r.catalogue_no "
        "FROM coverage c JOIN outlets o ON o.id = c.outlet_id "
        "LEFT JOIN artists a ON a.id = c.artist_id LEFT JOIN releases r ON r.id = c.release_id "
        "WHERE (:kind = 'all' OR c.kind = :kind) ORDER BY c.day DESC, c.id DESC",
        {"kind": kind},
    ).fetchall()
    counts = {r["kind"]: r["n"] for r in conn.execute(
        "SELECT kind, COUNT(*) AS n FROM coverage GROUP BY kind")}
    data.update({
        "outlets": outlets[:12],
        "coverage": coverage,
        "kind": kind,
        "counts": counts,
        "coverage_total": len(coverage),
        "reach_90": sum(o["reach_now"] for o in outlets),
        "reach_prev": sum(o["reach_prev"] for o in outlets),
    })
    if htmx(request):
        return page(request, "partials/press_results.html", data)
    return page(request, "press.html", data)


# --------------------------------------------------------------------------- data quality
def issue_payload(conn):
    rows = conn.execute(
        "SELECT i.*, r.title, r.catalogue_no, a.name AS artist FROM issues i "
        "LEFT JOIN releases r ON r.id = i.release_id "
        "LEFT JOIN artists a ON a.id = r.artist_id "
        "ORDER BY i.resolved, i.kind, i.id").fetchall()
    open_rows = [r for r in rows if not r["resolved"]]
    resolved = [r for r in rows if r["resolved"]]
    by_kind: dict[str, int] = {}
    for row in open_rows:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + 1
    return {
        "open_rows": open_rows,
        "resolved_rows": resolved,
        "open_count": len(open_rows),
        "resolved_count": len(resolved),
        "by_kind": by_kind,
        "artists": conn.execute("SELECT id, name FROM artists ORDER BY name").fetchall(),
    }


@app.get("/data-quality", response_class=HTMLResponse)
def data_quality(request: Request, conn=Depends(get_db)):
    failed = maybe_forced_failure(request, conn, "data-quality")
    if failed:
        return failed
    data = context(request, conn)
    data.update(issue_payload(conn))
    data["fix_errors"] = {}
    if htmx(request):
        return page(request, "partials/dq_table.html", data)
    return page(request, "data_quality.html", data)


@app.post("/data-quality/{issue_id}/fix")
def fix_issue(
    request: Request,
    issue_id: int,
    value: str = Form(""),
    csrf: str = Form(""),
    conn=Depends(get_db),
):
    require_csrf(request, csrf)
    issue = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if not issue:
        raise HTTPException(status_code=404, detail="Unknown import row.")
    data = context(request, conn)
    error = None
    value = value.strip()
    resolution = ""

    if issue["resolved"]:
        error = "This row is already resolved."
    elif issue["kind"] == "missing_isrc":
        if not ISRC.match(value.upper()):
            error = ("An ISRC is 12 characters: 2 country letters, 3 registrant characters, "
                     "then 7 digits. Example: QZCP2600123.")
        else:
            conn.execute("UPDATE releases SET isrc = ? WHERE id = ?", (value.upper(), issue["release_id"]))
            resolution = f"ISRC {value.upper()} written to the release row."
    elif issue["kind"] == "duplicate_upload":
        if value not in (issue["payload_a"], issue["payload_b"]):
            error = "Choose which delivery to keep."
        else:
            kept = value
            dropped = issue["payload_b"] if kept == issue["payload_a"] else issue["payload_a"]
            if dropped.startswith("CP-IMP"):
                conn.execute("UPDATE releases SET status = 'archived', note = ? WHERE id = ?",
                             ("Archived: duplicate delivery of " + kept, issue["release_id"]))
            resolution = f"Kept {kept}; removed {dropped} from the import."
    elif issue["kind"] == "unmatched_artist":
        artist = conn.execute("SELECT name FROM artists WHERE id = ?", (value,)).fetchone()
        if not artist:
            error = "Pick an artist from the roster."
        else:
            conn.execute("INSERT INTO import_aliases(alias, artist_id) VALUES (?, ?) "
                         "ON CONFLICT(alias) DO UPDATE SET artist_id = excluded.artist_id",
                         (issue["payload_a"], value))
            resolution = f"“{issue['payload_a']}” now maps to {artist['name']}."
    else:
        error = "No fix is defined for this row type."

    if error:
        data.update(issue_payload(conn))
        data["fix_errors"] = {issue_id: error}
        data["fix_value"] = {issue_id: value}
        return page(request, "partials/dq_table.html", data, status_code=200)

    conn.execute("UPDATE issues SET resolved = 1, resolution = ? WHERE id = ?",
                 (resolution, issue_id))
    conn.commit()
    request.session["flash"] = {"kind": "ok", "text": resolution}
    data.update(issue_payload(conn))
    data["fix_errors"] = {}
    if htmx(request):
        return page(request, "partials/dq_table.html", data)
    return RedirectResponse("/data-quality", status_code=303)


# --------------------------------------------------------------------------- settings
@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, conn=Depends(get_db)):
    failed = maybe_forced_failure(request, conn, "settings")
    if failed:
        return failed
    data = context(request, conn)
    data["saved"] = request.query_params.get("saved") == "1"
    return page(request, "settings.html", data)


@app.post("/settings")
def settings_save(
    request: Request,
    currency: str = Form("GBP"),
    default_range: str = Form("this_month"),
    distribution_fee: str = Form("15"),
    default_artist_rate: str = Form("19"),
    csrf: str = Form(""),
    conn=Depends(get_db),
):
    require_csrf(request, csrf)
    errors = []
    if currency not in core.CURRENCIES:
        errors.append("Choose USD, GBP or EUR.")
    if default_range not in core.PRESETS:
        errors.append("Choose a default period from the list.")
    try:
        fee = float(distribution_fee)
        if not 0 <= fee <= 40:
            errors.append("Distribution fee must be between 0 and 40%.")
    except ValueError:
        fee = 15.0
        errors.append("Distribution fee must be a number.")
    try:
        rate = float(default_artist_rate)
        if not 5 <= rate <= 50:
            errors.append("Default artist rate must be between 5 and 50%.")
    except ValueError:
        rate = 19.0
        errors.append("Default artist rate must be a number.")

    data = context(request, conn)
    if errors:
        data.update({
            "errors": errors,
            "draft": {"currency": currency, "default_range": default_range,
                      "distribution_fee": distribution_fee, "default_artist_rate": default_artist_rate},
        })
        return page(request, "settings.html", data, status_code=200)

    db.write_setting(conn, "currency", currency)
    db.write_setting(conn, "default_range", default_range)
    db.write_setting(conn, "distribution_fee", f"{fee:g}")
    db.write_setting(conn, "default_artist_rate", f"{rate:g}")
    request.session["flash"] = {"kind": "ok",
                                "text": "Settings saved. Every page now uses these values."}
    return RedirectResponse("/settings?saved=1", status_code=303)


@app.get("/healthz", response_class=PlainTextResponse)
def healthz():
    return "ok"


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    return "User-agent: *\nAllow: /\n"
