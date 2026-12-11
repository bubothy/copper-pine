"""Deterministic seed data for Copper & Pine.

Run through `db.ensure_seeded()` on first boot, or directly:

    python seed.py            # rebuild copperpine.db
"""
from __future__ import annotations

import datetime as dt
import random

from core import ANCHOR, MONTH_NAMES

SEED = 20261211
TODAY = dt.date(2026, 12, 11)

PERIODS = [
    f"{2025 + (m // 12)}-{m % 12 + 1:02d}" for m in range(24)
]  # 2025-01 ... 2026-12

STREAM_TARGETS = [
    1_010_000, 1_035_000, 1_028_000, 1_060_000, 1_085_000, 1_072_000,
    1_115_000, 1_130_000, 1_108_000, 1_155_000, 1_180_000, 1_215_000,
    1_200_000, 1_228_000, 1_245_000, 1_270_000, 1_295_000, 1_280_000,
    1_315_000, 1_340_000, 1_305_000, 1_355_000, 1_382_000, 1_400_000,
]

PLATFORMS = [
    # id, name, short, revenue per 1,000 streams (USD)
    ("spotify", "Spotify", "Spotify", 3.35),
    ("apple", "Apple Music", "Apple", 6.90),
    ("youtube", "YouTube Music", "YouTube", 1.15),
    ("bandcamp", "Bandcamp", "Bandcamp", 9.40),
]

ARTISTS = [
    # id, name, kind, city, royalty rate (None = default in settings), advance, signed
    ("art-01", "Maren Voss", "Solo", "Portland, OR", 0.215, 9000.0, "2019-04-02"),
    ("art-02", "The Quiet Hours", "Band", "Olympia, WA", 0.195, 14000.0, "2017-09-12"),
    ("art-03", "Hollis Fray", "Solo", "Leeds, UK", 0.225, 6500.0, "2021-02-18"),
    ("art-04", "Delta Rhododendron", "Band", "Vancouver, BC", 0.185, 0.0, "2022-06-30"),
    ("art-05", "Pale Freight", "Duo", "Glasgow, UK", 0.205, 4200.0, "2020-11-05"),
    ("art-06", "June Alder", "Solo", "Eugene, OR", None, 2500.0, "2026-03-14"),
    ("art-07", "Sable & Wren", "Duo", "Dublin, IE", 0.190, 0.0, "2018-05-21"),
    ("art-08", "Owen Marsh Trio", "Ensemble", "Seattle, WA", 0.175, 800.0, "2016-10-01"),
    ("art-09", "Cassidy Vane", "Solo", "Los Angeles, CA", 0.230, 11000.0, "2021-08-09"),
    ("art-10", "Lowland Choir", "Collective", "Bristol, UK", 0.180, 0.0, "2023-01-27"),
    ("art-11", "Tamsin Rae", "Solo", "Austin, TX", 0.210, 3000.0, "2024-02-16"),
    ("art-12", "Fleet Meridian", "Band", "Chicago, IL", None, 1500.0, "2026-07-08"),
]

ADJECTIVES = [
    "Cold", "Paper", "Long", "Blue", "Slow", "Northern", "Amber", "Quiet",
    "Heavy", "Open", "Distant", "Bright", "Low", "Salt", "Copper", "Pine",
    "Winter", "Hollow", "Third", "Small", "Golden", "Broken", "Green", "Wide",
    "Late", "Soft", "Iron", "Tidal", "Dark", "Common", "First", "Last",
    "Pale", "Ragged", "Silver", "Wire",
]
NOUNS = [
    "Signal", "Weather", "Field", "Harbour", "Lantern", "Crossing", "Machine",
    "Garden", "Letter", "Freight", "Morning", "Hymn", "River", "Shoreline",
    "Hills", "Furnace", "Season", "Record", "Anchor", "Weathervane", "Meadow",
    "Highway", "Tunnel", "Chapel", "Transmission", "Orchard", "Fever", "Coast",
    "Static", "Mercer", "Postcard", "Factory", "Loam", "Cabin", "Current",
    "Ridge",
]
FORMATS = ["LP", "CD", "Digital", "Cassette", "7\"", "2xLP"]
FORMAT_WEIGHTS = [27, 17, 31, 12, 8, 5]
RELEASE_NOTES = [
    "Cut at Jackpot! Recording, Portland. 500 copies, 180g.",
    "Mixed by Anna Kline over two winters in Anacortes.",
    "Recorded live to half-inch tape at Chem19, Glasgow.",
    "Digital only, home-recorded on a Tascam 388.",
    "Second pressing of 300 on clear vinyl, hand-numbered.",
    "Lathe cut by the band, 80 copies, sold at shows.",
    "Engineered by Peter Mudge at Electrical Audio.",
    "Mastered for streaming at 24-bit from the original mixes.",
    "Original sessions lost; rebuilt from rehearsal tapes.",
    "Co-released with Hearth & Loam in Dublin.",
]


def _release_dates(rng: random.Random, count: int, signed: str) -> list[dt.date]:
    start = dt.date.fromisoformat(signed) + dt.timedelta(days=rng.randint(90, 420))
    if start.year > 2022:
        start = dt.date(2019, 3, 1) + dt.timedelta(days=rng.randint(0, 300))
    span = (dt.date(2027, 4, 30) - start).days
    dates = sorted(start + dt.timedelta(days=rng.randint(0, span)) for _ in range(count))
    return dates


def _status(release_date: dt.date, rng: random.Random) -> str:
    if release_date > TODAY:
        return "scheduled"
    age = (TODAY - release_date).days
    if age > 2200 and rng.random() < 0.55:
        return "archived"
    if rng.random() < 0.03:
        return "pulled"
    return "live"


def build(conn) -> dict:
    rng = random.Random(SEED)
    for table in [
        "monthly", "weekly", "release_splits", "coverage", "outlet_daily", "outlets",
        "issues", "ar_notes", "ar_artists", "changes", "royalty_disputes",
        "import_aliases", "releases", "artists", "platforms",
    ]:
        conn.execute(f"DELETE FROM {table}")

    # ---- roster and catalogue -------------------------------------------------
    for row in ARTISTS:
        conn.execute(
            "INSERT INTO artists(id, name, kind, city, royalty_rate, advance_total, signed_on, roster_note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (*row, f"{row[2]} on the roster since {row[6][:4]}."),
        )

    artist_names = {a[0]: a[1] for a in ARTISTS}
    releases = []
    title_seen: set[str] = set()
    for index, artist in enumerate(ARTISTS):
        dates = _release_dates(rng, 20, artist[6])
        for n, release_date in enumerate(dates):
            title = f"{ADJECTIVES[(index * 7 + n * 5) % len(ADJECTIVES)]} {NOUNS[(index * 11 + n * 3) % len(NOUNS)]}"
            if title in title_seen:
                title = f"{title} (II)"
            suffix = 2
            while title in title_seen:
                suffix += 1
                title = f"{title} ({suffix})"
            title_seen.add(title)
            number = index * 20 + n + 1
            fmt = rng.choices(FORMATS, weights=FORMAT_WEIGHTS, k=1)[0]
            override = None
            if number % 23 == 0:
                override = 0.25
            elif number % 31 == 0:
                override = 0.16
            releases.append({
                "id": f"rel-{number:03d}",
                "catalogue_no": f"CP-{number:03d}",
                "artist_id": artist[0],
                "title": title,
                "format": fmt,
                "release_date": release_date.isoformat(),
                "status": _status(release_date, rng),
                "royalty_rate": override,
                "isrc": f"QZCP{release_date.year % 100:02d}{number:05d}".ljust(12, "0")[:12],
                "note": RELEASE_NOTES[(number * 3) % len(RELEASE_NOTES)],
            })

    conn.executemany(
        "INSERT INTO releases(id, catalogue_no, artist_id, title, format, release_date, status, "
        "royalty_rate, isrc, note) VALUES (:id, :catalogue_no, :artist_id, :title, :format, "
        ":release_date, :status, :royalty_rate, :isrc, :note)",
        releases,
    )

    # ---- splits: 1 to 3 credited artists, shares sum to 100 -------------------
    splits = []
    for index, release in enumerate(releases):
        primary = release["artist_id"]
        if index % 4 == 0:
            partner = ARTISTS[(index // 4 + 3) % len(ARTISTS)][0]
            if partner == primary:
                partner = ARTISTS[(index // 4 + 5) % len(ARTISTS)][0]
            shares = rng.choice([(60.0, 40.0), (55.0, 45.0), (70.0, 30.0)])
            splits.append((release["id"], primary, shares[0]))
            splits.append((release["id"], partner, shares[1]))
        elif index % 17 == 0:
            partner = ARTISTS[(index + 6) % len(ARTISTS)][0]
            if partner == primary:
                partner = ARTISTS[(index + 7) % len(ARTISTS)][0]
            third = ARTISTS[(index + 9) % len(ARTISTS)][0]
            splits.extend([(release["id"], primary, 50.0), (release["id"], partner, 30.0)])
            if third not in (primary, partner):
                splits.append((release["id"], third, 20.0))
        else:
            splits.append((release["id"], primary, 100.0))
    conn.executemany("INSERT INTO release_splits(release_id, artist_id, share_pct) VALUES (?, ?, ?)", splits)
    conn.executemany(
        "INSERT INTO platforms(id, name, short, rpm) VALUES (?, ?, ?, ?)", PLATFORMS
    )

    # ---- monthly streams and revenue -----------------------------------------
    end = dt.date(int(ANCHOR[:4]), int(ANCHOR[5:]), 28)
    release_lookup = {r["id"]: r for r in releases}
    weights: dict[str, list[float]] = {}
    for release_index, release in enumerate(releases):
        released = dt.date.fromisoformat(release["release_date"])
        age = (end - released).days
        if released > TODAY:
            # A delivery that has not reached the stores cannot have streams yet.
            weights[release["id"]] = [0.0] * len(PERIODS)
            continue
        popularity = rng.lognormvariate(0.0, 0.55)
        decay = 1.0 / (1.0 + (max(age, 0) / 1100.0) ** 1.4)
        freshness = 2.1 if age < 130 else 1.0
        series = []
        for i, period in enumerate(PERIODS):
            p_start = dt.date(int(period[:4]), int(period[5:]), 1)
            if p_start < dt.date(released.year, released.month, 1) - dt.timedelta(days=20):
                series.append(0.0)
                continue
            ramp = 0.0 if p_start < dt.date(released.year, released.month, 1) else 1.0
            season = 1.0 + 0.05 * rng.random() + (0.07 if int(period[5:]) in (10, 11, 12) else 0.0)
            trend = 1.0 + 0.06 * (i / len(PERIODS))
            # A handful of releases get a real December push, the way a playlist add or
            # a support tour shows up in the ledger. Without this the month is flat noise.
            campaign = 1.0
            if period == "2026-12":
                if release_index % 27 == 4:
                    campaign = 2.3
                elif release_index % 31 == 9:
                    campaign = 1.65
                elif release_index % 43 == 12:
                    campaign = 0.55
            series.append(popularity * decay * freshness * ramp * season * trend * campaign)
        weights[release["id"]] = series

    platform_base = {"spotify": 0.615, "apple": 0.212, "youtube": 0.121, "bandcamp": 0.052}
    monthly_rows = []
    per_period_totals = {}
    for index, period in enumerate(PERIODS):
        column = [weights[r["id"]][index] for r in releases]
        total_weight = sum(column)
        if total_weight <= 0:
            continue
        target = STREAM_TARGETS[index]
        period_total = 0
        for release, weight in zip(releases, column):
            if weight <= 0:
                continue
            streams = int(round(target * weight / total_weight))
            if streams <= 0:
                continue
            period_total += streams
            drift = 0.012 * (index - 12) / 12.0
            shares = {
                "spotify": platform_base["spotify"] - drift,
                "apple": platform_base["apple"] + drift * 0.4,
                "youtube": platform_base["youtube"],
                "bandcamp": platform_base["bandcamp"] + drift * 0.6,
            }
            allocated = 0
            ordered = list(PLATFORMS)
            for p_index, (pid, _name, _short, rpm) in enumerate(ordered):
                if p_index == len(ordered) - 1:
                    share_streams = streams - allocated
                else:
                    share_streams = int(round(streams * shares[pid]))
                    allocated += share_streams
                if share_streams <= 0:
                    continue
                gross = round(share_streams / 1000.0 * rpm * (0.97 + rng.random() * 0.06), 2)
                monthly_rows.append((release["id"], period, pid, share_streams, gross))
        per_period_totals[period] = period_total

    conn.executemany(
        "INSERT INTO monthly(release_id, period, platform_id, streams, gross) VALUES (?, ?, ?, ?, ?)",
        monthly_rows,
    )

    # ---- last 26 weeks of streams per release --------------------------------
    weeks = []
    monday = dt.date(2026, 12, 7)
    for i in range(26):
        weeks.append(monday - dt.timedelta(days=7 * (25 - i)))
    week_month = {w.isoformat(): f"{w.year}-{w.month:02d}" for w in weeks}
    month_streams: dict[tuple[str, str], int] = {}
    for release_id, period, _pid, streams, _gross in monthly_rows:
        key = (release_id, period)
        month_streams[key] = month_streams.get(key, 0) + streams
    weekly_rows = []
    for release in releases:
        total = sum(month_streams.get((release["id"], week_month[w.isoformat()]), 0) for w in weeks)
        if total <= 0:
            continue
        raw = []
        for i, week in enumerate(weeks):
            trend = 0.86 + 0.28 * (i / (len(weeks) - 1))
            raw.append(max(0.05, trend * (0.86 + rng.random() * 0.28)))
        # Three-week smoothing keeps the weekly line readable rather than a sawtooth.
        raw = [raw[max(0, i - 1)] * 0.25 + raw[i] * 0.5 + raw[min(len(raw) - 1, i + 1)] * 0.25
               for i in range(len(raw))]
        scale = total / sum(raw)
        alloc = 0
        for i, week in enumerate(weeks):
            value = int(round(raw[i] * scale)) if i < len(weeks) - 1 else total - alloc
            alloc += value
            weekly_rows.append((release["id"], week.isoformat(), max(0, value)))
    conn.executemany("INSERT INTO weekly(release_id, week_start, streams) VALUES (?, ?, ?)", weekly_rows)

    # ---- press, playlists and 180 days of outlet reach ----------------------
    outlets = [
        ("out-01", "Uncut", "press", "UK"),
        ("out-02", "The FADER", "press", "US"),
        ("out-03", "Pitchfork", "press", "US"),
        ("out-04", "NPR Music", "press", "US"),
        ("out-05", "The Line of Best Fit", "press", "UK"),
        ("out-06", "KEXP", "radio", "US"),
        ("out-07", "Bandcamp Daily", "press", "US"),
        ("out-08", "Under the Radar", "press", "US"),
        ("out-09", "Fresh Finds Folk", "playlist", "US"),
        ("out-10", "Indie Chillout", "playlist", "US"),
        ("out-11", "New Music Friday UK", "playlist", "UK"),
        ("out-12", "Late Night Drive", "playlist", "US"),
    ]
    conn.executemany("INSERT INTO outlets(id, name, kind, country) VALUES (?, ?, ?, ?)", outlets)
    daily_rows = []
    day = TODAY - dt.timedelta(days=179)
    indexes = {o[0]: i for i, o in enumerate(outlets)}
    while day <= TODAY:
        for outlet in outlets:
            base = [260, 900, 1500, 2100, 620, 1300, 480, 410, 5200, 3800, 2600, 1700][indexes[outlet[0]]]
            wobble = 0.9 + rng.random() * 0.2
            weekday = 1.06 if day.weekday() < 5 else 0.94
            lift = 1.0
            if outlet[2] == "playlist" and day >= dt.date(2026, 11, 6):
                lift = 1.35
            daily_rows.append((outlet[0], day.isoformat(), int(base * wobble * weekday * lift)))
        day += dt.timedelta(days=1)
    conn.executemany("INSERT INTO outlet_daily(outlet_id, day, reach) VALUES (?, ?, ?)", daily_rows)

    headline_templates = {
        "out-01": "{title} is a patient, generous record",
        "out-02": "{artist} on leaving the city for the coast",
        "out-03": "{artist}: {title} review, 7.6",
        "out-04": "New Music Friday: {artist}",
        "out-05": "{artist} announces a run of small rooms",
        "out-06": "Live session: {artist} at the Columbia City Theater",
        "out-07": "The story behind {artist}'s hand-cut lathe",
        "out-08": "{artist} is the quietest signing of the year",
        "out-09": "{title} added to Fresh Finds Folk",
        "out-10": "{title} lands on Indie Chillout",
        "out-11": "{artist} makes New Music Friday UK",
        "out-12": "Late Night Drive picks up {artist}'s {title}",
    }
    coverage_plan = [
        ("out-01", 7), ("out-02", 21), ("out-03", 34), ("out-03", 96),
        ("out-04", 12), ("out-05", 45), ("out-06", 58), ("out-07", 18),
        ("out-08", 63), ("out-09", 27), ("out-10", 39), ("out-11", 52),
        ("out-12", 74),
    ]
    coverage_rows = []
    live = [r for r in releases if r["status"] in ("live", "archived")]
    for i, (outlet_id, days_ago) in enumerate(coverage_plan):
        release = live[(i * 13 + 5) % len(live)]
        kind = next(o[2] for o in outlets if o[0] == outlet_id)
        headline = headline_templates[outlet_id].format(
            title=release["title"], artist=artist_names[release["artist_id"]])
        coverage_rows.append((
            i + 1, outlet_id, release["id"], release["artist_id"],
            (TODAY - dt.timedelta(days=days_ago)).isoformat(), headline,
            [210000, 96000, 1480000, 620000, 84000, 240000, 120000, 61000,
             310000, 260000, 180000, 130000, 175000][i], kind,
        ))
    conn.executemany(
        "INSERT INTO coverage(id, outlet_id, release_id, artist_id, day, headline, reach, kind) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", coverage_rows
    )

    # ---- A&R pipeline --------------------------------------------------------
    ar_rows = [
        ("ar-01", "Wren Halloway", "demo", "Tacoma, WA", "Support slot, Tractor Tavern", 3, "2026-10-02",
         "Four-track demo, one voice and a nylon guitar."),
        ("ar-02", "Mira Sefton", "demo", "Belfast, UK", "Friend of Lowland Choir", 4, "2026-10-14",
         "Sends a new voice note every fortnight. Strong hooks."),
        ("ar-03", "The Bitter Roots", "demo", "Boise, ID", "Unsolicited Bandcamp", 2, "2026-10-21",
         "Loud, loose, recorded in a garage. Needs a producer."),
        ("ar-04", "Aidan Cho", "demo", "Seoul, KR", "Playlist submission", 3, "2026-11-01",
         "Instrumental piano pieces; streaming numbers are small but steady."),
        ("ar-05", "Juniper Law", "demo", "Asheville, NC", "Support slot, Grey Eagle", 4, "2026-11-08",
         "Toured with Tamsin Rae in 2025. Wants a two-record deal."),
        ("ar-06", "Nadia Brandt", "demo", "Berlin, DE", "Label fair, Reeperbahn", 3, "2026-11-19",
         "Sings in German and English. No UK presence yet."),
        ("ar-07", "Cass Fenwick", "interested", "Portland, OR", "Support slot, Mississippi Studios", 4, "2026-09-12",
         "Replied to the first email in 20 minutes. Budget is the sticking point."),
        ("ar-08", "Riverbend", "interested", "Halifax, NS", "Sync agent introduction", 4, "2026-09-28",
         "Three-piece, strong live tape. Asking for a 50/50 net deal."),
        ("ar-09", "Saoirse Lyle", "interested", "Galway, IE", "Hollis Fray co-write", 5, "2026-10-09",
         "Wrote two of the best songs on the Fray record. Wants to stay independent."),
        ("ar-10", "Tolu Adeyemi", "interested", "Manchester, UK", "Bandcamp Daily feature", 4, "2026-10-30",
         "Jazz-adjacent, plays with a fixed quartet. Two nights at Band on the Wall."),
        ("ar-11", "The Lantern Keepers", "interested", "Duluth, MN", "KEXP session", 3, "2026-11-14",
         "Six members, hard to tour. Considering an EP licence only."),
        ("ar-12", "Bea Rutledge", "signed", "Portland, OR", "Roster referral", 5, "2026-06-04",
         "Signed 12 Jun. Debut EP scheduled for March 2027."),
        ("ar-13", "Cold Harbour", "signed", "St. John's, NL", "Demo, 2025", 4, "2026-07-18",
         "Two-album deal. Advance partly recoupable against streaming."),
        ("ar-14", "Yusuf Kaya", "signed", "Rotterdam, NL", "Pitchfork review of the self-release", 5, "2026-08-22",
         "Signed 2 Sep. First single is in the can."),
        ("ar-15", "Fen & Marrow", "signed", "Manchester, UK", "The Line of Best Fit demo feature", 4, "2026-09-30",
         "Signing announced. Working with a producer in Salford."),
        ("ar-16", "Greta Molloy", "declined", "Dublin, IE", "Direct approach", 2, "2026-05-11",
         "Passed: too close to Sable & Wren's sound, and the ask was high."),
        ("ar-17", "Harbour Lights", "declined", "Vancouver, BC", "Support slot", 2, "2026-07-02",
         "Passed: no touring plans and a catalog already licensed elsewhere."),
        ("ar-18", "Otis Penrose", "declined", "Nashville, TN", "Publisher referral", 3, "2026-08-16",
         "Passed for now. Wants another listen in the spring."),
    ]
    conn.executemany(
        "INSERT INTO ar_artists(id, name, stage, city, source, potential, added, note) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ar_rows
    )
    note_text = [
        ("Kate", "Sent the deal memo. Wants the advance paid in two parts."),
        ("Ravi", "Listened twice. The second half is stronger than the singles."),
        ("Kate", "Booking agent says there is a support run in March."),
        ("Ravi", "Ask them for stems before the mix session."),
    ]
    note_rows = []
    note_id = 1
    for i, row in enumerate(ar_rows):
        for n in range(2 + (i % 3)):
            day = dt.date.fromisoformat(row[6]) + dt.timedelta(days=6 + n * 9)
            if day > TODAY:
                break
            author, text = note_text[(i + n) % len(note_text)]
            note_rows.append((note_id, row[0], day.isoformat(), author, text))
            note_id += 1
    conn.executemany("INSERT INTO ar_notes(id, ar_id, day, author, body) VALUES (?, ?, ?, ?, ?)", note_rows)

    # ---- import exceptions ---------------------------------------------------
    live_sorted = sorted(live, key=lambda r: r["id"])
    issues = []
    issue_id = 1
    candidates = [r for r in live_sorted if r["format"] in ("Cassette", "7\"")]
    missing = candidates[::3][:11]
    for release in missing:
        conn.execute("UPDATE releases SET isrc = NULL WHERE id = ?", (release["id"],))
        issues.append((
            issue_id, "missing_isrc", f"No ISRC on {release['catalogue_no']}",
            f"{artist_names[release['artist_id']]} — {release['title']} ({release['format']}, "
            f"{release['release_date'][:7]}). The distributor rejected the delivery until an ISRC is added.",
            release["id"], None, None, "2026-11-24", 0, None,
        ))
        issue_id += 1
    duplicates = [r for r in live_sorted if r["format"] in ("Digital", "LP")][::9][:7]
    for n, release in enumerate(duplicates):
        issues.append((
            issue_id, "duplicate_upload", f"Duplicate delivery for {release['catalogue_no']}",
            f"The same audio arrived twice: {release['catalogue_no']} and import row "
            f"CP-IMP-{chr(65 + n)}. Streams are split across both rows, so neither matches the distributor report.",
            release["id"], release["catalogue_no"], f"CP-IMP-{chr(65 + n)}", "2026-12-02", 0, None,
        ))
        issue_id += 1
    aliases = [
        ("Quiet Hours, The", "art-02"), ("M. Voss", "art-01"), ("H. Fray", "art-03"),
        ("Delta Rhododendron ", "art-04"), ("Pale Frieght", "art-05"),
        ("Sable and Wren", "art-07"), ("Owen Marsh", "art-08"), ("Cassidy  Vane", "art-09"),
    ]
    for alias, artist_id in aliases:
        release = next(r for r in live_sorted if r["artist_id"] == artist_id)
        issues.append((
            issue_id, "unmatched_artist", f"Artist name not matched: “{alias}”",
            f"Royalty statement line for {release['catalogue_no']} arrived with the artist name "
            f"“{alias}”. The import could not match it to the roster, so the line is held.",
            release["id"], alias, None, "2026-12-04", 0, None,
        ))
        issue_id += 1

    for n in range(3):
        row = list(issues[n])
        row[8] = 1
        row[9] = f"Hand-checked with the distributor on 2026-12-0{6 + n}."
        issues[n] = tuple(row)
    conn.executemany(
        "INSERT INTO issues(id, kind, summary, detail, release_id, payload_a, payload_b, opened, "
        "resolved, resolution) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", issues
    )

    # ---- change log, computed from the seeded rows ---------------------------
    changes = _build_changes(conn, artist_names, releases)
    conn.executemany(
        "INSERT INTO changes(period, subject, kind, delta, unit, note) VALUES (?, ?, ?, ?, ?, ?)",
        changes,
    )

    # One dispute is open at seed time.
    conn.execute(
        "INSERT INTO royalty_disputes(artist_id, period, reason, raised_on) VALUES (?, ?, ?, ?)",
        ("art-09", ANCHOR, "Distributor deducted a playlist fee we did not agree to.", "2026-12-05"),
    )

    conn.commit()
    return {
        "releases": len(releases),
        "monthly_rows": len(monthly_rows),
        "weekly_rows": len(weekly_rows),
        "issues": len(issues),
        "streams_dec": per_period_totals.get(ANCHOR, 0),
    }


def _build_changes(conn, artist_names, releases) -> list[tuple]:
    """Real deltas between November and December 2026."""
    rows = []
    dec = {r["platform_id"]: r for r in conn.execute(
        "SELECT platform_id, SUM(gross) AS gross, SUM(streams) AS streams FROM monthly "
        "WHERE period = '2026-12' GROUP BY platform_id")}
    nov = {r["platform_id"]: r for r in conn.execute(
        "SELECT platform_id, SUM(gross) AS gross, SUM(streams) AS streams FROM monthly "
        "WHERE period = '2026-11' GROUP BY platform_id")}
    names = {"spotify": "Spotify", "apple": "Apple Music", "youtube": "YouTube Music", "bandcamp": "Bandcamp"}
    for pid in names:
        delta = dec[pid]["gross"] - nov[pid]["gross"]
        share = delta / nov[pid]["gross"] * 100 if nov[pid]["gross"] else 0
        rows.append((
            ANCHOR, f"{names[pid]} net revenue", "platform", round(delta, 2), "USD",
            f"{share:+.1f}% on November, on {dec[pid]['streams']:,} streams. "
            f"{'Rate held flat.' if pid != 'bandcamp' else 'Two digital bundles sold through the store.'}",
        ))

    artist_delta = conn.execute(
        "SELECT a.id, a.name, "
        "(SELECT SUM(gross) FROM monthly m JOIN releases r2 ON r2.id = m.release_id "
        "  WHERE r2.artist_id = a.id AND m.period = '2026-12') AS dec, "
        "(SELECT SUM(gross) FROM monthly m JOIN releases r2 ON r2.id = m.release_id "
        "  WHERE r2.artist_id = a.id AND m.period = '2026-11') AS nov "
        "FROM artists a ORDER BY (dec - nov) DESC LIMIT 1").fetchone()
    if artist_delta:
        rows.append((
            ANCHOR, f"{artist_delta['name']} revenue", "artist",
            round(artist_delta["dec"] - artist_delta["nov"], 2), "USD",
            f"Led by the October LP; {artist_delta['name']} is now the roster's second largest earner this month.",
        ))

    fmt = conn.execute(
        "SELECT r.format, "
        "SUM(CASE WHEN m.period = '2026-12' THEN m.streams ELSE 0 END) AS dec, "
        "SUM(CASE WHEN m.period = '2026-11' THEN m.streams ELSE 0 END) AS nov "
        "FROM monthly m JOIN releases r ON r.id = m.release_id "
        "WHERE m.period IN ('2026-11', '2026-12') GROUP BY r.format "
        "ORDER BY dec DESC LIMIT 1").fetchone()
    if fmt:
        rows.append((
            ANCHOR, f"{fmt['format']} streams", "catalogue", fmt["dec"] - fmt["nov"], "streams",
            f"{fmt['dec']:,} streams this month against {fmt['nov']:,} in November. "
            "Physical formats add Bandcamp revenue but no streaming volume.",
        ))

    mover = conn.execute(
        "SELECT r.title, a.name, "
        "SUM(CASE WHEN m.period = '2026-12' THEN m.streams ELSE 0 END) AS dec, "
        "SUM(CASE WHEN m.period = '2026-11' THEN m.streams ELSE 0 END) AS nov "
        "FROM monthly m JOIN releases r ON r.id = m.release_id "
        "JOIN artists a ON a.id = r.artist_id "
        "WHERE m.period IN ('2026-11', '2026-12') GROUP BY m.release_id "
        "ORDER BY (dec - nov) DESC LIMIT 1").fetchone()
    if mover:
        rows.append((
            ANCHOR, f"{mover['title']} — {mover['name']}", "release",
            mover["dec"] - mover["nov"], "streams",
            (f"New in December: {mover['dec']:,} streams in its first month. "
             "Playlist adds on 6 December account for most of the gain.")
            if mover["nov"] == 0 else
            (f"{mover['dec']:,} streams in December, up from {mover['nov']:,} in November. "
             "New playlist adds on 6 December account for most of the gain."),
        ))

    added = conn.execute(
        "SELECT COUNT(*) AS n FROM releases WHERE release_date LIKE '2026-12%'").fetchone()["n"]
    rows.append((
        ANCHOR, "Releases added to the catalogue", "catalogue", added, "releases",
        "Deliveries dated December 2026. Metadata for two of them is still incomplete.",
    ))

    open_issues = conn.execute("SELECT COUNT(*) AS n FROM issues WHERE resolved = 0").fetchone()["n"]
    rows.append((
        ANCHOR, "Open import exceptions", "operations", -open_issues, "rows",
        f"{open_issues} rows are held back from the royalty run until they are fixed.",
    ))

    return rows


if __name__ == "__main__":
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from db import DB_PATH, connect, init_schema

    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    connection = connect()
    init_schema(connection)
    summary = build(connection)
    print("seeded", summary)
