# SeatDesk

A secured seat-booking desk for intercity bus travel built on a deterministic SQLite/SQLAlchemy inventory database (`DESK_NOW = "2026-12-01 09:00:00"`) and a FastAPI REST API with role-based JWT authentication. All data is synthetic and generated deterministically by `seed_data.py`. All monetary values are in Indian Rupees (INR).

## Repository Contents

- `seed_data.py` — Supplied deterministic seed generator (`DESK_NOW`, `DEMO_PASSWORD`, `build()`).
- `mock_llm.py` — Supplied offline stand-ins (`mock_parse_trip_request`, `mock_embed`).
- `advisories.py` — Supplied passenger policy advisories (`ADVISORIES`).
- `db.py` — SQLAlchemy engine, `SessionLocal`, `Base`, and `get_db()` dependency.
- `models.py` — SQLAlchemy 2.x ORM models (`User`, `Route`, `Trip`, `Booking`, `Ledger`) using `mapped_column`.
- `load_seed.py` — Repeatable seed loader (`load()`) that drops/recreates tables, hashes passwords with `bcrypt`, and inserts rows in parent-before-child order.
- `sql/reports.sql` — Operations SQL queries `R1`–`R5`.
- `schemas.py` — Pydantic v2 request and response schemas (excluding `password_hash` from all outputs; includes `TripQuery` for Part C).
- `security.py` — `bcrypt` password hashing/verification, HS256 JWT helpers, and role dependencies (`get_current_user`, `require_roles`).
- `algo.py` — Standard-library algorithms toolkit (`merge_sorted`, `second_highest_fare`, `duplicate_bookings`, `pairs_for_budget_nested`, `pairs_for_budget_hashed`, `cosine_similarity`).
- `llm_client.py` — Offline `mock_parse_trip_request` wrapper (`extract_trip_query`) with optional `LLM_MODE=gemini` support.
- `main.py` — FastAPI application, timing/logging middleware (`X-Process-Time`), CORS configuration, background notification writer (`notifications.log`), and Part B + Part C REST endpoints.
- `requirements.txt` — Pinned Python dependencies.
- `.env.example` — Committed environment configuration template (`DATABASE_URL`, `JWT_SECRET`, `JWT_EXPIRE_MINUTES`, `LLM_MODE`, `GEMINI_API_KEY`).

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

Create `.env` from `.env.example` (never commit `.env`):

```bash
# Windows PowerShell:
Copy-Item .env.example .env
# macOS/Linux:
# cp .env.example .env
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

Start the Part B API server:

```bash
uvicorn main:app --port 8000
```

Interactive OpenAPI documentation is available at `http://localhost:8000/docs`.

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

## Part B — Secured Booking API Verification

### Walkthrough (`W01`–`W28`)

Executed sequentially against a freshly seeded database (`python load_seed.py`):

```text
W01: GET /health -> 200 {'status': 'ok'}
W02: POST /auth/login (aarav@mail.test, wrong password) -> 401 {'detail': 'Wrong email or password'}
     POST /auth/login (unknown email / >72-byte password) -> 401 {'detail': 'Wrong email or password'}
W03: GET /auth/me (aarav) -> 200 {'id': 5, 'email': 'aarav@mail.test', 'full_name': 'Aarav Rao', 'role': 'passenger'} (no password_hash)
W04: GET /auth/me (no token) -> 401 {'detail': 'Not authenticated'}
W05: POST /auth/register (new.user@mail.test) -> 201 {'token_type': 'bearer', 'access_token': '<redacted>'}
W06: POST /auth/register (new.user@mail.test again) -> 400 {'detail': 'Email already registered'}
W07: POST /auth/register (password "short") -> 422; (>72 bytes) -> 422
W08: GET /trips -> 200 total=40, page=1, limit=10, ids=[2, 3, 4, 5, 7, 8, 9, 10, 12, 13], X-Process-Time=0.009702,
     first item={'id': 2, 'origin': 'Bengaluru', 'destination': 'Chennai', 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00', 'bus_type': 'AC Sleeper', 'fare_inr': 920, 'seats_left': 26}
W09: GET /trips?origin=Pune&destination=Goa -> 200 total=4, ids=[42, 43, 44, 45]
W10: GET /trips?max_fare=600 -> 200 total=12, ids=[5, 8, 9, 10, 22, 23, 24, 25, 27, 28]
W11: GET /trips?origin=pune&destination=goa&max_fare=800 -> 200 total=2, ids=[42, 43]
W12: GET /trips?page=2&limit=15 -> 200 total=40, page=2, limit=15, ids=[20, 22, 23, 24, 25, 27, 28, 29, 30, 32, 33, 34, 35, 37, 38]
W13: GET /trips?max_fare=0 -> 422; GET /trips?limit=51 -> 422
W14: GET /trips/22 -> 200 {'id': 22, 'origin': 'Pune', 'destination': 'Mumbai', 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00', 'bus_type': 'AC Seater', 'fare_inr': 280, 'seats_left': 35};
     GET /trips/999 -> 404 {'detail': 'Trip not found'}
W15: GET /operator/summary (aarav) -> 403 {'detail': 'Insufficient permissions'}
W16: GET /operator/summary (ops.manager) -> 200 {'revenue_inr': 182705, 'bookings_by_status': {'cancelled': 18, 'completed': 16, 'confirmed': 62, 'held': 14}, 'busiest_route': 'Goa to Mumbai', 'busiest_route_seats': 38}
W17: POST /operator/release-stale-holds (ops.manager) -> 200 {'released': 12, 'booking_ids': [8, 11, 14, 25, 28, 58, 63, 78, 104, 105, 106, 107]};
     POST /operator/release-stale-holds (second call) -> 200 {'released': 0, 'booking_ids': []}
W18: GET /operator/summary (ops.manager) -> 200 {'revenue_inr': 182705, 'bookings_by_status': {'cancelled': 30, 'completed': 16, 'confirmed': 62, 'held': 2}, 'busiest_route': 'Goa to Mumbai', 'busiest_route_seats': 34}
W19: POST /bookings {"trip_id": 22, "seats": 3} (aarav) -> 201 {'id': 111, 'trip_id': 22, 'passenger_id': 5, 'seats': 3, 'amount_inr': 840, 'status': 'held', 'created_at': '2026-12-01 09:00:00'};
     notifications.log appended: booking 111: trip=22 passenger=5 seats=3 amount_inr=840 status=held;
     GET /trips/22 -> seats_left=32
W20: POST /bookings invalid cases (seats 0, seats 7, trip 999, trip 1 departed, ops.manager, no token) -> [422, 422, 404, 400, 403, 401]
W21: POST /bookings {"trip_id": 15, "seats": 6} (aarav) x4 -> 201 ids [112, 113, 114, 115] (amount_inr 8940 each);
     GET /trips/15 -> seats_left=0;
     POST /bookings {"trip_id": 15, "seats": 1} (aarav) -> 400 {'detail': 'Not enough seats available: 0 seats are left'}
W22: POST /bookings/111/pay (diya) -> 403; (aarav) -> 200 status='confirmed'; (aarav again) -> 400
W23: GET /operator/summary (ops.manager) -> 200 {'revenue_inr': 183545, 'bookings_by_status': {'cancelled': 30, 'completed': 16, 'confirmed': 63, 'held': 6}, 'busiest_route': 'Bengaluru to Hyderabad', 'busiest_route_seats': 47}
W24: PATCH /bookings/111/status (aarav {"status":"boarded"}, cond {"status":"completed"}, cond {"status":"held"}, cond {"status":"boarded"}, cond {"status":"boarded"}, cond {"status":"completed"}, aarav cancel) -> [403, 400, 422, 200, 400, 200, 400]
W25: POST /bookings/3/cancel (dev) -> 200 {'id': 3, 'status': 'cancelled', 'refund_inr': 740};
     POST /bookings/18/cancel (ishaan) -> 200 {'id': 18, 'status': 'cancelled', 'refund_inr': 2034};
     POST /bookings/1/cancel (rohan) -> 200 {'id': 1, 'status': 'cancelled', 'refund_inr': 0};
     POST /bookings/1/cancel (rohan again) -> 400;
     POST /bookings/6/cancel (kabir) -> 200 {'id': 6, 'status': 'cancelled', 'refund_inr': 0};
     POST /bookings/2/cancel (rohan) -> 403
W26: GET /bookings?status=held (ops.manager) -> 200 total=5, ids=[38, 112, 113, 114, 115]
W27: GET /bookings (aarav) -> 200 total=15, ids=[22, 27, 28, 35, 41, 62, 72, 82, 91, 106];
     GET /bookings (conductor.one) -> 403;
     GET /bookings (ops.manager) -> 200 total=115
W28: GET /operator/summary (ops.manager) -> 200 {'revenue_inr': 180771, 'bookings_by_status': {'cancelled': 34, 'completed': 17, 'confirmed': 59, 'held': 5}, 'busiest_route': 'Bengaluru to Hyderabad', 'busiest_route_seats': 45}
Ledger after W28: 105 rows total, 14 refunds.
```

### Tampered JWT Verification

```text
GET /auth/me with altered JWT payload (role changed to "operator"):
  -> 401 {'detail': 'Invalid or expired token'}
GET /auth/me with altered JWT signature:
  -> 401 {'detail': 'Invalid or expired token'}
```

### Live Server & CORS Preflight Evidence (`uvicorn main:app --port 8000`)

```text
GET /health -> 200 {'status': 'ok'}, header X-Process-Time: 0.000568
GET /docs   -> 200 (Swagger UI served)

OPTIONS /bookings with Origin: http://localhost:5500, Access-Control-Request-Method: POST
  -> 200
  -> access-control-allow-origin: http://localhost:5500
  -> access-control-allow-methods: DELETE, GET, HEAD, OPTIONS, PATCH, POST, PUT, QUERY

OPTIONS /bookings with Origin: http://evil.test, Access-Control-Request-Method: POST
  -> 400
  -> (no access-control-allow-origin header present)
```

## Part C — Algorithms Toolkit and Assistant Layer

### C1 — Algorithms Complexity & Measured Pair Counts

| Function | Time Complexity | Measured Work (50 Seeded Trips) | Notes |
|---|---|---|---|
| `merge_sorted(a, b, key=...)` | $O(n + m)$ | — | Two-pointer single pass; ties take from `a` first. |
| `second_highest_fare(fares)` | $O(n)$ | `second_highest_fare(fares) = 1500` | Single pass tracking largest and second-largest distinct values. |
| `duplicate_bookings(bookings)` | $O(n)$ avg (+ output sort) | `[(6, 15), (15, 48), (18, 47), (20, 43)]` | Single pass counting `(passenger_id, trip_id)` pairs in a dict. |
| `pairs_for_budget_nested(fares, budget)` | $O(n^2)$ | `1225` comparisons ($50 \times 49 / 2$) | Nested loop over all index pairs `i < j`. |
| `pairs_for_budget_hashed(fares, budget)` | $O(n)$ avg (+ short result sort) | `50` dictionary lookups | One hash-map lookup per fare for `budget - fare`. |

A Python dictionary lookup is $O(1)$ average time because the key is hashed directly to a table slot rather than scanning earlier elements, so each lookup stays constant-time regardless of how long the fares list grows.

Measured pair results on the 50 seeded trip fares:
- `budget = 1000`: `[(0, 25), (2, 24), (23, 42), (27, 42)]` (`1225` nested comparisons vs `50` hashed lookups).
- `budget = 1500`: `[(0, 34), (2, 33), (17, 29), (20, 30), (20, 43), (25, 40), (35, 45), (35, 47), (42, 44), (45, 46), (46, 47)]` (`1225` nested comparisons vs `50` hashed lookups).

### C2 — Combined Timetable (`GET /routes/{route_id}/timetable`)

```text
GET /routes/1/timetable?operator_a=Coastline+Express&operator_b=Highway+Kings
  -> 200 [2, 3, 4, 5] (Highway Kings 2026-12-01 18:00:00, Coastline Express 2026-12-02 06:15:00,
     Highway Kings 2026-12-02 21:45:00, Coastline Express 2026-12-03 10:00:00)
GET /routes/1/timetable?operator_a=Highway+Kings&operator_b=Coastline+Express
  -> 200 identical list
GET /routes/1/timetable?operator_a=Highway+Kings&operator_b=Nobody
  -> 200 [2, 4]
GET /routes/999/timetable?operator_a=Highway+Kings&operator_b=Coastline+Express
  -> 404 {'detail': 'Route not found'}
GET /routes/1/timetable?operator_a=Highway+Kings
  -> 422
```

### C3 — Free-Text Trip Search (`POST /ai/search`, `LLM_MODE=mock`)

```text
"Pune to Goa under 800"
  -> 200 parsed={'origin': 'Pune', 'destination': 'Goa', 'max_fare_inr': 800, 'bus_type': None}, total=2, ids=[42, 43]
"I need an AC sleeper from Mumbai to Goa below INR 1,200"
  -> 200 parsed={'origin': 'Mumbai', 'destination': 'Goa', 'max_fare_inr': 1200, 'bus_type': 'AC Sleeper'}, total=0, ids=[]
"non ac bus Hyderabad to Pune"
  -> 200 parsed={'origin': 'Hyderabad', 'destination': 'Pune', 'max_fare_inr': None, 'bus_type': 'Non-AC Seater'}, total=2, ids=[47, 48]
"anything leaving Chennai"
  -> 200 parsed={'origin': 'Chennai', 'destination': None, 'max_fare_inr': None, 'bus_type': None}, total=4, ids=[7, 8, 9, 10]
"cheap bus to Bengaluru within 600 rupees"
  -> 200 parsed={'origin': None, 'destination': 'Bengaluru', 'max_fare_inr': 600, 'bus_type': None}, total=3, ids=[8, 9, 10]
"hello there"
  -> 502 {'detail': 'Could not parse trip search request: Model returned an empty reply'}
"Delhi to Jaipur under 500"
  -> 502 {'detail': 'Could not parse trip search request: Model returned an empty reply'}
```

### C4 — Cosine Similarity & Policy Search (`GET /advisories/search`)

Unit checks (`math.isclose` with `abs_tol=1e-9`):

```text
cosine_similarity([1, 0], [1, 0]) = 1.0
cosine_similarity([1, 0], [0, 1]) = 0.0
cosine_similarity([0, 0], [1, 1]) = 0.0
cosine_similarity([1, 2, 3], [2, 4, 6]) = 1.0
cosine_similarity([1, 1, 0], [1, 0, 1]) = 0.5 (within float tolerance)
```

Advisory search (`top_k=3`):

```text
q="refund for cancelling a ticket"
  -> [(1, 'Cancellation and refund policy', 0.4042), (3, 'Boarding time', 0.3397), (8, 'Delayed departure', 0.2981)]
q="luggage kg allowance"
  -> [(2, 'Luggage allowance', 0.6236), (6, 'Rest stops', 0.2722), (3, 'Boarding time', 0.2265)]
q="pay seat hold within minutes"
  -> [(5, 'Seat hold timer', 0.6025), (7, 'Child fares', 0.2683), (3, 'Boarding time', 0.2631)]
q="child ticket"
  -> [(7, 'Child fares', 0.4243), (3, 'Boarding time', 0.2774), (8, 'Delayed departure', 0.1826)]
GET /advisories/search?q=ab -> 422
```
