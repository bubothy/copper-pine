"""SQLite access and schema for Copper & Pine."""
from __future__ import annotations

import os
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("COPPER_PINE_DB", os.path.join(HERE, "copperpine.db"))

SCHEMA = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artists (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL,
    city          TEXT NOT NULL,
    royalty_rate  REAL,
    advance_total REAL NOT NULL DEFAULT 0,
    signed_on     TEXT NOT NULL,
    roster_note   TEXT
);

CREATE TABLE IF NOT EXISTS releases (
    id            TEXT PRIMARY KEY,
    catalogue_no  TEXT NOT NULL UNIQUE,
    artist_id     TEXT NOT NULL REFERENCES artists(id),
    title         TEXT NOT NULL,
    format        TEXT NOT NULL,
    release_date  TEXT NOT NULL,
    status        TEXT NOT NULL,
    royalty_rate  REAL,
    isrc          TEXT,
    note          TEXT
);
CREATE INDEX IF NOT EXISTS idx_releases_artist ON releases(artist_id);

CREATE TABLE IF NOT EXISTS release_splits (
    release_id TEXT NOT NULL REFERENCES releases(id),
    artist_id  TEXT NOT NULL REFERENCES artists(id),
    share_pct  REAL NOT NULL,
    PRIMARY KEY (release_id, artist_id)
);

CREATE TABLE IF NOT EXISTS platforms (
    id    TEXT PRIMARY KEY,
    name  TEXT NOT NULL,
    short TEXT NOT NULL,
    rpm   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS monthly (
    release_id  TEXT NOT NULL REFERENCES releases(id),
    period      TEXT NOT NULL,
    platform_id TEXT NOT NULL REFERENCES platforms(id),
    streams     INTEGER NOT NULL,
    gross       REAL NOT NULL,
    PRIMARY KEY (release_id, period, platform_id)
);
CREATE INDEX IF NOT EXISTS idx_monthly_period ON monthly(period);

CREATE TABLE IF NOT EXISTS weekly (
    release_id TEXT NOT NULL REFERENCES releases(id),
    week_start TEXT NOT NULL,
    streams    INTEGER NOT NULL,
    PRIMARY KEY (release_id, week_start)
);

CREATE TABLE IF NOT EXISTS outlets (
    id      TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    kind    TEXT NOT NULL,
    country TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outlet_daily (
    outlet_id TEXT NOT NULL REFERENCES outlets(id),
    day       TEXT NOT NULL,
    reach     INTEGER NOT NULL,
    PRIMARY KEY (outlet_id, day)
);

CREATE TABLE IF NOT EXISTS coverage (
    id         INTEGER PRIMARY KEY,
    outlet_id  TEXT NOT NULL REFERENCES outlets(id),
    release_id TEXT REFERENCES releases(id),
    artist_id  TEXT REFERENCES artists(id),
    day        TEXT NOT NULL,
    headline   TEXT NOT NULL,
    reach      INTEGER NOT NULL,
    kind       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS changes (
    id      INTEGER PRIMARY KEY,
    period  TEXT NOT NULL,
    subject TEXT NOT NULL,
    kind    TEXT NOT NULL,
    delta   REAL NOT NULL,
    unit    TEXT NOT NULL,
    note    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS issues (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,
    summary    TEXT NOT NULL,
    detail     TEXT NOT NULL,
    release_id TEXT,
    payload_a  TEXT,
    payload_b  TEXT,
    opened     TEXT NOT NULL,
    resolved   INTEGER NOT NULL DEFAULT 0,
    resolution TEXT
);

CREATE TABLE IF NOT EXISTS ar_artists (
    id        TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    stage     TEXT NOT NULL,
    city      TEXT NOT NULL,
    source    TEXT NOT NULL,
    potential INTEGER NOT NULL,
    added     TEXT NOT NULL,
    note      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ar_notes (
    id     INTEGER PRIMARY KEY,
    ar_id  TEXT NOT NULL REFERENCES ar_artists(id),
    day    TEXT NOT NULL,
    author TEXT NOT NULL,
    body   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS royalty_disputes (
    artist_id  TEXT NOT NULL,
    period     TEXT NOT NULL,
    reason     TEXT NOT NULL,
    raised_on  TEXT NOT NULL,
    PRIMARY KEY (artist_id, period)
);

CREATE TABLE IF NOT EXISTS import_aliases (
    alias     TEXT PRIMARY KEY,
    artist_id TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "currency": "USD",
    "default_range": "this_month",
    "distribution_fee": "15",
    "default_artist_rate": "19",
}


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    for key, value in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))
    conn.commit()


def read_settings(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    values = dict(DEFAULT_SETTINGS)
    values.update({r["key"]: r["value"] for r in rows})
    return values


def write_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()


def is_empty(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(*) AS n FROM releases").fetchone()
    return row["n"] == 0


def ensure_seeded() -> None:
    """Create the database and fill it on first run."""
    fresh = not os.path.exists(DB_PATH)
    conn = connect()
    init_schema(conn)
    if fresh or is_empty(conn):
        import seed

        seed.build(conn)
    conn.close()
