# SeatDesk — Secured Seat-Booking Desk for Intercity Bus Travel

SeatDesk is an intercity bus seat-inventory, booking, and corridor operations system built with SQLAlchemy, FastAPI, a standard-library algorithms toolkit, an offline assistant layer, and a plain HTML/CSS/JavaScript browser client.

## Run

Run these commands from a clean clone of the repository:

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# On Linux / macOS:
source .venv/bin/activate
# On Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

# 2. Install pinned dependencies
pip install -r requirements.txt

# 3. Copy the runnable environment template
cp .env.example .env
# (On Windows PowerShell: Copy-Item .env.example .env)

# 4. Load the deterministic seed database
python load_seed.py

# 5. Start the REST API server on port 8000
uvicorn main:app --port 8000
```

In a second terminal, serve the browser client on port 5500:

```bash
cd web
python -m http.server 5500
```

Open `http://localhost:5500` in a browser (the API's CORS policy allows `http://localhost:5500` specifically, not `127.0.0.1`). Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

## Configuration

SeatDesk reads configuration from `.env` via `python-dotenv` (see `.env.example`):

| Key | Default in `.env.example` | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./seatdesk.db` | SQLAlchemy connection string; defaults to local SQLite if unset. |
| `JWT_SECRET` | `seatdesk-dev-secret-key-at-least-32-chars-long` | HS256 signing secret (at least 32 characters for PyJWT). |
| `JWT_EXPIRE_MINUTES` | `60` | JWT token lifetime in minutes (evaluated against UTC wall clock). |
| `LLM_MODE` | `mock` | Trip-query parser mode (`mock` uses `mock_llm.py`; `gemini` uses Google Gemini). |
| `GEMINI_API_KEY` | *(blank)* | Optional API key used only when `LLM_MODE=gemini`. |

### Optional Hosted Database or Model

- **PostgreSQL:** Set `DATABASE_URL` to a PostgreSQL connection string (with `psycopg[binary]` or `psycopg2-binary` installed) and run `python load_seed.py`. Because `load_seed.py` inserts rows with explicit `id` values, PostgreSQL primary-key sequences must be advanced after seeding (`load_seed.py` runs `SELECT setval(pg_get_serial_sequence('<table_name>', 'id'), COALESCE((SELECT MAX(id) FROM <table_name>), 1))` automatically for `users`, `routes`, `trips`, `bookings`, and `ledger` when connected to PostgreSQL).
- **Hosted LLM (`LLM_MODE=gemini`):** Install `google-genai`, set `LLM_MODE=gemini`, and provide `GEMINI_API_KEY` in `.env` (never commit `.env`). All graded checkpoints run in default `LLM_MODE=mock` without keys or network access.

## Endpoint table

| Method & Path | Role(s) | Success Status | Failure Statuses |
| --- | --- | --- | --- |
| `GET /health` | Anyone | `200` | — |
| `POST /auth/register` | Anyone | `201` | `400` (duplicate email), `422` (invalid field or password <8 chars / >72 bytes) |
| `POST /auth/login` | Anyone | `200` | `401` (`Wrong email or password`), `422` (missing fields) |
| `GET /auth/me` | Any signed-in user | `200` | `401` (missing, invalid, or expired token) |
| `GET /trips` | Anyone | `200` | `422` (invalid query constraints) |
| `GET /trips/{trip_id}` | Anyone | `200` | `404` (unknown trip) |
| `POST /bookings` | `passenger` | `201` | `400` (departed or insufficient seats), `401`, `403`, `404`, `422` |
| `GET /bookings` | `passenger` (own), `operator` (all) | `200` | `401`, `403` (`conductor`), `422` |
| `POST /bookings/{booking_id}/pay` | `passenger` (owner) | `200` | `400` (not `held`), `401`, `403` (not owner / wrong role), `404` |
| `PATCH /bookings/{booking_id}/status` | `operator`, `conductor` | `200` | `400` (invalid transition), `401`, `403`, `404`, `422` (status not `boarded`/`completed`) |
| `POST /bookings/{booking_id}/cancel` | `passenger` (owner) | `200` | `400` (not cancellable), `401`, `403` (not owner / wrong role), `404` |
| `GET /operator/summary` | `operator` | `200` | `401`, `403` |
| `POST /operator/release-stale-holds` | `operator` | `200` | `401`, `403` |
| `GET /routes/{route_id}/timetable` | Anyone | `200` | `404` (unknown route), `422` (missing `operator_a` or `operator_b`) |
| `POST /ai/search` | Anyone | `200` | `422` (invalid body), `502` (empty or invalid model reply) |
| `GET /advisories/search` | Anyone | `200` | `422` (`q` missing/<3 chars or `top_k` outside `1..8`) |

## Algorithms

Implemented in `algo.py` using only the Python standard library:

| Function | Time Complexity | Notes / Measured Operation Counts |
| --- | --- | --- |
| `merge_sorted(a, b, key)` | O(n + m) | Two-pointer single pass; ties take elements from `a` first. |
| `second_highest_fare(fares)` | O(n) | Single pass tracking largest and second-largest distinct fares; returns `None` if fewer than two distinct values. |
| `duplicate_bookings(bookings)` | O(n + k log k) | Single-pass frequency map over `n` bookings, sorting the `k` duplicate `(passenger_id, trip_id)` pairs. |
| `pairs_for_budget_nested(fares, budget)` | O(n^2) | Nested loops over `i < j`; measured `1225` pair comparisons on the 50 seeded trip fares (`50 * 49 / 2`). |
| `pairs_for_budget_hashed(fares, budget)` | O(n) pass (+ result sort) | Dictionary of previously seen indices; measured `50` dictionary lookups on the 50 seeded trip fares. |

A dictionary lookup does not grow with the list's length because Python's `dict` hashes the complement fare directly to a table slot in O(1) expected time rather than scanning earlier elements one by one.

## Verification log

### Part A — Seed Loader and SQL Reports (R1–R5)

`python seed_data.py`:

```text
{'users': 20, 'routes': 10, 'trips': 50, 'bookings': 110, 'ledger': 102}
```

`python load_seed.py` (run twice consecutively):

```text
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
```

**R1 — Non-cancelled bookings by route (10 rows):**

```text
Cols: ['origin', 'destination', 'bookings', 'seats', 'amount_inr']
('Bengaluru', 'Chennai', 6, 24, 16440)
('Bengaluru', 'Hyderabad', 11, 27, 33070)
('Chennai', 'Bengaluru', 9, 21, 12230)
('Goa', 'Mumbai', 16, 38, 37440)
('Hyderabad', 'Bengaluru', 7, 21, 27900)
('Hyderabad', 'Pune', 10, 18, 14220)
('Mumbai', 'Goa', 7, 17, 15450)
('Mumbai', 'Pune', 10, 29, 9730)
('Pune', 'Goa', 8, 24, 22100)
('Pune', 'Mumbai', 8, 21, 6620)
```

**R2 — Bus types with non-cancelled revenue > 60000 (2 rows):**

```text
Cols: ['bus_type', 'amount_inr']
('AC Seater', 67750)
('AC Sleeper', 70000)
```

**R3 — Trips with zero bookings (4 rows):**

```text
Cols: ['id', 'origin', 'destination', 'bookings']
(13, 'Bengaluru', 'Hyderabad', 0)
(17, 'Hyderabad', 'Bengaluru', 0)
(20, 'Hyderabad', 'Bengaluru', 0)
(50, 'Hyderabad', 'Pune', 0)
```

**R3 interpretation:** An `INNER JOIN` between `trips` and `bookings` would return `46` of the 50 trips (only those with at least one booking, dropping the 4 unbooked trips). In R3, `COUNT(*)` would report `1` for each of the four empty trips instead of `0`, because the `LEFT JOIN` emits one NULL-padded row on the booking side for each unmatched trip and `COUNT(*)` counts rows regardless of NULLs, whereas `COUNT(b.id)` ignores NULLs.

**R4 — Held bookings created before `2026-12-01 08:45:00` (12 rows):**

```text
Cols: ['id', 'created_at']
(8, '2026-12-01 08:40:00')
(11, '2026-12-01 08:02:00')
(14, '2026-12-01 08:34:00')
(25, '2026-12-01 08:02:00')
(28, '2026-12-01 08:07:00')
(58, '2026-12-01 08:41:00')
(63, '2026-12-01 08:44:00')
(78, '2026-12-01 08:29:00')
(104, '2026-12-01 08:36:00')
(105, '2026-12-01 08:09:00')
(106, '2026-12-01 08:20:00')
(107, '2026-12-01 08:21:00')
```

**R5 — Ledger summary by `entry_type` (2 rows):**

```text
Cols: ['entry_type', 'entries', 'amount_inr']
('charge', 90, 195670)
('refund', 12, 12965)
```

### Part B — API Walkthrough (W01–W28) and CORS Evidence

Executed against a freshly seeded database in exact order:

```text
W01 | GET /health | HTTP 200 | {"status":"ok"}
W02 | POST /auth/login aarav wrong password | HTTP 401 | {"detail":"Wrong email or password"}
W03 | GET /auth/me (aarav) | HTTP 200 | {"id":5,"email":"aarav@mail.test","full_name":"Aarav Rao","role":"passenger"}
TAMPERED_TOKEN | GET /auth/me altered signature | HTTP 401 | {"detail":"Invalid or expired token"}
W04 | GET /auth/me no token | HTTP 401 | {"detail":"Not authenticated"}
W05 | POST /auth/register new.user@mail.test | HTTP 201 | {"access_token":"<jwt>","token_type":"bearer"}
W06 | POST /auth/register duplicate | HTTP 400 | {"detail":"Email already registered"}
W07 | POST /auth/register short password | HTTP 422 | {"detail":[{"type":"value_error","loc":["body","password"],"msg":"Value error, Password must be at least 8 characters","input":"short","ctx":{"error":{}}}]}
W08 | GET /trips (X-Process-Time=0.008755) | HTTP 200 | total=40, page=1, limit=10, ids=[2, 3, 4, 5, 7, 8, 9, 10, 12, 13], first={"id":2,"origin":"Bengaluru","destination":"Chennai","operator":"Highway Kings","departure_at":"2026-12-01 18:00:00","bus_type":"AC Sleeper","fare_inr":920,"seats_left":26}
W09 | GET /trips?origin=Pune&destination=Goa | HTTP 200 | total=4, ids=[42, 43, 44, 45]
W10 | GET /trips?max_fare=600 | HTTP 200 | total=12, ids=[5, 8, 9, 10, 22, 23, 24, 25, 27, 28]
W11 | GET /trips?origin=pune&destination=goa&max_fare=800 | HTTP 200 | total=2, ids=[42, 43]
W12 | GET /trips?page=2&limit=15 | HTTP 200 | total=40, page=2, limit=15, ids=[20, 22, 23, 24, 25, 27, 28, 29, 30, 32, 33, 34, 35, 37, 38]
W13a | GET /trips?max_fare=0 | HTTP 422 | {"detail":[{"type":"greater_than","loc":["query","max_fare"],"msg":"Input should be greater than 0","input":"0","ctx":{"gt":0}}]}
W13b | GET /trips?limit=51 | HTTP 422 | {"detail":[{"type":"less_than_equal","loc":["query","limit"],"msg":"Input should be less than or equal to 50","input":"51","ctx":{"le":50}}]}
W14a | GET /trips/22 | HTTP 200 | {"id":22,"origin":"Pune","destination":"Mumbai","operator":"Highway Kings","departure_at":"2026-12-01 18:00:00","bus_type":"AC Seater","fare_inr":280,"seats_left":35}
W14b | GET /trips/999 | HTTP 404 | {"detail":"Trip not found"}
W15 | GET /operator/summary (aarav) | HTTP 403 | {"detail":"Insufficient permissions"}
W16 | GET /operator/summary (ops.manager) | HTTP 200 | {"revenue_inr":182705,"bookings_by_status":{"cancelled":18,"completed":16,"confirmed":62,"held":14},"busiest_route":"Goa to Mumbai","busiest_route_seats":38}
W17a | POST /operator/release-stale-holds (1st) | HTTP 200 | {"released":12,"booking_ids":[8,11,14,25,28,58,63,78,104,105,106,107]}
W17b | POST /operator/release-stale-holds (2nd) | HTTP 200 | {"released":0,"booking_ids":[]}
W18 | GET /operator/summary (ops.manager after release) | HTTP 200 | {"revenue_inr":182705,"bookings_by_status":{"cancelled":30,"completed":16,"confirmed":62,"held":2},"busiest_route":"Goa to Mumbai","busiest_route_seats":34}
W19 | POST /bookings trip 22 seats 3 (aarav) | HTTP 201 | {"id":111,"trip_id":22,"passenger_id":5,"seats":3,"amount_inr":840,"status":"held","created_at":"2026-12-01 09:00:00"} (notifications.log has "booking 111: ...", GET /trips/22 seats_left=32)
W20 | invalid bookings checks | seats=0 -> 422; seats=7 -> 422; trip_id=999 -> 404; trip_id=1 -> 400; ops.manager -> 403; no token -> 401
W21 | POST /bookings trip 15 seats 6 x4 -> 201 (ids 112..115, amount_inr 8940); GET /trips/15 seats_left=0; 1 more seat -> HTTP 400 | {"detail":"Only 0 seats are left"}
W22 | POST /bookings/111/pay | diya -> 403; aarav -> 200 {"id":111,"trip_id":22,"passenger_id":5,"seats":3,"amount_inr":840,"status":"confirmed","created_at":"2026-12-01 09:00:00"}; aarav again -> 400
W23 | GET /operator/summary (ops.manager) | HTTP 200 | {"revenue_inr":183545,"bookings_by_status":{"cancelled":30,"completed":16,"confirmed":63,"held":6},"busiest_route":"Bengaluru to Hyderabad","busiest_route_seats":47}
W24 | PATCH /bookings/111/status + cancel | aarav boarded -> 403; conductor completed -> 400; conductor held -> 422; conductor boarded -> 200; conductor boarded again -> 400; conductor completed -> 200; aarav cancel completed -> 400
W25 | cancellations | booking 3 (dev) -> 200 {"id":3,"status":"cancelled","refund_inr":740}; booking 18 (ishaan) -> 200 {"id":18,"status":"cancelled","refund_inr":2034}; booking 1 (rohan) -> 200 {"id":1,"status":"cancelled","refund_inr":0}; booking 1 again -> 400; booking 6 (kabir) -> 200 {"id":6,"status":"cancelled","refund_inr":0}; booking 2 (rohan) -> 403
W26 | GET /bookings?status=held (ops.manager) | HTTP 200 | total=5, ids=[38, 112, 113, 114, 115]
W27 | GET /bookings | aarav -> 200 total=15 ids=[22, 27, 28, 35, 41, 62, 72, 82, 91, 106]; conductor.one -> 403; ops.manager -> 200 total=115
W28 | GET /operator/summary (final) | HTTP 200 | {"revenue_inr":180771,"bookings_by_status":{"cancelled":34,"completed":17,"confirmed":59,"held":5},"busiest_route":"Bengaluru to Hyderabad","busiest_route_seats":45}
LEDGER AFTER W28: total=105, refunds=14
```

**CORS preflight evidence:**

```text
OPTIONS /bookings (Origin: http://localhost:5500, Access-Control-Request-Method: POST)
-> HTTP 200, access-control-allow-origin: http://localhost:5500

OPTIONS /bookings (Origin: http://evil.test, Access-Control-Request-Method: POST)
-> HTTP 400, access-control-allow-origin: None (absent)
```

**OpenAPI `/docs` check:** `GET /docs` returned HTTP `200` and `/openapi.json` listed all 15 endpoints.

### Part C — Algorithms, Timetable, AI Search, and Advisory Search

**C1 — `algo.py` checkpoints:**

```text
merge_sorted([360, 540, 1320], [375, 540, 900]) -> [360, 375, 540, 540, 900, 1320]
merge_sorted([], [5]) -> [5]
merge_sorted([(1, 'a'), (2, 'a')], [(1, 'b'), (2, 'b')], key=lambda t: t[0]) -> [(1, 'a'), (1, 'b'), (2, 'a'), (2, 'b')]
second_highest_fare([920, 700, 920, 690, 700]) -> 700
second_highest_fare([500, 500]) -> None
second_highest_fare([]) -> None
duplicate_bookings([{"passenger_id": 1, "trip_id": 2}, {"passenger_id": 1, "trip_id": 2}, {"passenger_id": 1, "trip_id": 2}, {"passenger_id": 3, "trip_id": 2}]) -> [(1, 2)]

On seed_data.build() (50 trips, 110 bookings):
second_highest_fare(fares) -> 1500
duplicate_bookings(bookings) -> [(6, 15), (15, 48), (18, 47), (20, 43)]
pairs_for_budget_nested(fares, 1000) -> ([(0, 25), (2, 24), (23, 42), (27, 42)], 1225)
pairs_for_budget_hashed(fares, 1000) -> ([(0, 25), (2, 24), (23, 42), (27, 42)], 50)
pairs_for_budget_nested(fares, 1500) -> ([(0, 34), (2, 33), (17, 29), (20, 30), (20, 43), (25, 40), (35, 45), (35, 47), (42, 44), (45, 46), (46, 47)], 1225)
pairs_for_budget_hashed(fares, 1500) -> ([(0, 34), (2, 33), (17, 29), (20, 30), (20, 43), (25, 40), (35, 45), (35, 47), (42, 44), (45, 46), (46, 47)], 50)
```

**C2 — Combined timetable (`GET /routes/{route_id}/timetable`):**

```text
GET /routes/1/timetable?operator_a=Coastline Express&operator_b=Highway Kings -> HTTP 200
[{'trip_id': 2, 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00'}, {'trip_id': 3, 'operator': 'Coastline Express', 'departure_at': '2026-12-02 06:15:00'}, {'trip_id': 4, 'operator': 'Highway Kings', 'departure_at': '2026-12-02 21:45:00'}, {'trip_id': 5, 'operator': 'Coastline Express', 'departure_at': '2026-12-03 10:00:00'}]

Swapped operator_a / operator_b -> identical list
operator_a=Highway Kings&operator_b=Nobody -> trip_ids [2, 4]
GET /routes/999/timetable?operator_a=A&operator_b=B -> HTTP 404
GET /routes/1/timetable?operator_a=Highway Kings -> HTTP 422
```

**C3 — Free-text trip search (`POST /ai/search`, `LLM_MODE=mock`):**

```text
'Pune to Goa under 800' -> HTTP 200 | parsed={'origin': 'Pune', 'destination': 'Goa', 'max_fare_inr': 800, 'bus_type': None} total=2 ids=[42, 43]
'I need an AC sleeper from Mumbai to Goa below INR 1,200' -> HTTP 200 | parsed={'origin': 'Mumbai', 'destination': 'Goa', 'max_fare_inr': 1200, 'bus_type': 'AC Sleeper'} total=0 ids=[]
'non ac bus Hyderabad to Pune' -> HTTP 200 | parsed={'origin': 'Hyderabad', 'destination': 'Pune', 'max_fare_inr': None, 'bus_type': 'Non-AC Seater'} total=2 ids=[47, 48]
'anything leaving Chennai' -> HTTP 200 | parsed={'origin': 'Chennai', 'destination': None, 'max_fare_inr': None, 'bus_type': None} total=4 ids=[7, 8, 9, 10]
'cheap bus to Bengaluru within 600 rupees' -> HTTP 200 | parsed={'origin': None, 'destination': 'Bengaluru', 'max_fare_inr': 600, 'bus_type': None} total=3 ids=[8, 9, 10]
'hello there' -> HTTP 502
'Delhi to Jaipur under 500' -> HTTP 502
```

**C4 — Cosine similarity and policy search (`GET /advisories/search`):**

```text
cosine_similarity([1, 0], [1, 0]) -> 1.0
cosine_similarity([1, 0], [0, 1]) -> 0.0
cosine_similarity([0, 0], [1, 1]) -> 0.0
cosine_similarity([1, 2, 3], [2, 4, 6]) -> 1.0
cosine_similarity([1, 1, 0], [1, 0, 1]) -> 0.4999999999999999 (within 1e-9 of 0.5)

q='refund for cancelling a ticket' (top_k=3) -> [{'id': 1, 'title': 'Cancellation and refund policy', 'score': 0.4042}, {'id': 3, 'title': 'Boarding time', 'score': 0.3397}, {'id': 8, 'title': 'Delayed departure', 'score': 0.2981}]
q='luggage kg allowance' (top_k=3) -> [{'id': 2, 'title': 'Luggage allowance', 'score': 0.6236}, {'id': 6, 'title': 'Rest stops', 'score': 0.2722}, {'id': 3, 'title': 'Boarding time', 'score': 0.2265}]
q='pay seat hold within minutes' (top_k=3) -> [{'id': 5, 'title': 'Seat hold timer', 'score': 0.6025}, {'id': 7, 'title': 'Child fares', 'score': 0.2683}, {'id': 3, 'title': 'Boarding time', 'score': 0.2631}]
q='child ticket' (top_k=3) -> [{'id': 7, 'title': 'Child fares', 'score': 0.4243}, {'id': 3, 'title': 'Boarding time', 'score': 0.2774}, {'id': 8, 'title': 'Delayed departure', 'score': 0.1826}]
GET /advisories/search?q=ab -> HTTP 422
```

### Part D — Browser Client Checkpoints (F1–F10)

Executed against live servers (`http://127.0.0.1:8000` and `http://localhost:5500`) using `web/js/api.js` and `web/js/app.js` with `Origin: http://localhost:5500`:

```text
F1: 10 cards; #message = "40 trips found"
F2: 4 cards; #message = "4 trips found"; request = http://127.0.0.1:8000/trips?origin=Pune&destination=Goa; first card h3 = "Pune to Goa"
F3: #message = "Max fare must be a positive whole number" (for both "abc" and "0"); requests sent = 0
F4: #message = "12 trips found"; 10 cards
F5: 0 cards; one p.empty element reading "No trips found"
F6: #message = "Please log in first"; requests sent = 0
F7: #message = "Wrong email or password"; seatdesk_token in localStorage = undefined
F8: #message = "Logged in as diya@mail.test"; seatdesk_token parts = 3 (JWT with two dots)
F9: #message = "Seat held: booking #111, INR 620" (retained after reload)
F10: trip 42 seats left updated from "41 seats left" to "40 seats left"; #message = "Seat held: booking #111, INR 620"
```
