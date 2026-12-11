# SeatDesk

A secured seat-booking desk for intercity bus travel built as a four-part system (database inventory & SQL reports, secured REST API, algorithms & offline assistant layer, and plain HTML/CSS/JS client). All data is synthetic and generated deterministically by `seed_data.py` against a fixed desk clock (`DESK_NOW = "2026-12-01 09:00:00"`). All monetary values are in Indian Rupees (INR).

## Repository Contents (Part A)

- `seed_data.py` — Supplied deterministic seed generator (`DESK_NOW`, `DEMO_PASSWORD`, `build()`).
- `mock_llm.py` — Supplied offline stand-ins (`mock_parse_trip_request`, `mock_embed`).
- `advisories.py` — Supplied passenger policy advisories (`ADVISORIES`).
- `db.py` — SQLAlchemy engine, `SessionLocal`, `Base`, and `get_db()` dependency.
- `models.py` — SQLAlchemy 2.x ORM models (`User`, `Route`, `Trip`, `Booking`, `Ledger`) using `mapped_column`.
- `load_seed.py` — Repeatable seed loader (`load()`) that drops/recreates tables, hashes passwords with `bcrypt`, and inserts rows in parent-before-child order.
- `sql/reports.sql` — Operations SQL queries `R1`–`R5`.
- `requirements.txt` — Pinned Python dependencies.
- `.env.example` — Environment configuration template (`DATABASE_URL`, `JWT_SECRET`, `JWT_EXPIRE_MINUTES`).

## Run

Run these commands in order from the repository root (Python 3.11+):

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

Verify the deterministic seed generator (optional; writes `seed.json`):

```bash
python seed_data.py
```

Expected last line:

```text
{'users': 20, 'routes': 10, 'trips': 50, 'bookings': 110, 'ledger': 102}
```

Load the database (defaults to `sqlite:///./seatdesk.db`; run twice to verify repeatability):

```bash
python load_seed.py
python load_seed.py
```

Expected output (both runs):

```text
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
```

Run the Part A SQL reports (`sql/reports.sql`) against `seatdesk.db`:

```bash
python -c "import sqlite3; conn=sqlite3.connect('seatdesk.db'); blocks=[b.strip() for b in open('sql/reports.sql').read().split(';') if b.strip()]; [print(f'=== R{i} ===\n' + ' | '.join([d[0] for d in c.description]) + '\n' + '\n'.join(' | '.join(str(x) for x in r) for r in c.fetchall())) for i, b in enumerate(blocks, 1) for c in [conn.execute(b)]]"
```

## Part A — SQL Reports (R1–R5)

### R1 — Route Bookings, Seats, and Revenue (Excluding Cancelled)

```text
origin | destination | bookings | seats | amount_inr
Bengaluru | Chennai | 6 | 24 | 16440
Bengaluru | Hyderabad | 11 | 27 | 33070
Chennai | Bengaluru | 9 | 21 | 12230
Goa | Mumbai | 16 | 38 | 37440
Hyderabad | Bengaluru | 7 | 21 | 27900
Hyderabad | Pune | 10 | 18 | 14220
Mumbai | Goa | 7 | 17 | 15450
Mumbai | Pune | 10 | 29 | 9730
Pune | Goa | 8 | 24 | 22100
Pune | Mumbai | 8 | 21 | 6620
```

### R2 — Bus Types Exceeding INR 60,000 (Excluding Cancelled)

```text
bus_type | amount_inr
AC Sleeper | 70000
AC Seater | 67750
```

### R3 — Trips With Zero Bookings

```text
id | origin | destination | bookings
13 | Bengaluru | Hyderabad | 0
17 | Hyderabad | Bengaluru | 0
20 | Hyderabad | Bengaluru | 0
50 | Hyderabad | Pune | 0
```

### R4 — Stale Held Bookings (Created Before `2026-12-01 08:45:00`)

```text
id | created_at
8 | 2026-12-01 08:40:00
11 | 2026-12-01 08:02:00
14 | 2026-12-01 08:34:00
25 | 2026-12-01 08:02:00
28 | 2026-12-01 08:07:00
58 | 2026-12-01 08:41:00
63 | 2026-12-01 08:44:00
78 | 2026-12-01 08:29:00
104 | 2026-12-01 08:36:00
105 | 2026-12-01 08:09:00
106 | 2026-12-01 08:20:00
107 | 2026-12-01 08:21:00
```

### R5 — Ledger Totals by Entry Type

```text
entry_type | entries | amount_inr
charge | 90 | 195670
refund | 12 | 12965
```

### R3 Interpretation

An `INNER JOIN` between `trips` and `bookings` would return **46** of the 50 trips—only those that have at least one booking, silently dropping the 4 unbooked trips (13, 17, 20, and 50). Using `COUNT(*)` instead of `COUNT(b.id)` in `R3` would report **1** for each of those four empty trips, because `LEFT JOIN` still emits one joined row per unbooked trip with `NULL`s in all `bookings` columns, and `COUNT(*)` counts rows (including `NULL`-padded rows) whereas `COUNT(b.id)` only counts non-`NULL` booking IDs.
