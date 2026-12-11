# SeatDesk

A secured seat-booking desk for intercity bus travel built on a deterministic SQLite/SQLAlchemy inventory database (`DESK_NOW = "2026-12-01 09:00:00"`), a FastAPI REST API with role-based JWT authentication, an algorithms & offline assistant layer, and a plain HTML/CSS/JS browser client. All data is synthetic and generated deterministically by `seed_data.py`. All monetary values are in Indian Rupees (INR).

## 1. Run

Run these commands in order from a clean clone at the repository root (Python 3.11+):

```bash
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
cp .env.example .env
# Windows PowerShell: Copy-Item .env.example .env

python load_seed.py
```

Run `python load_seed.py` a second time to verify repeatability; both runs print:

```text
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
```

Start the REST API server (in terminal 1):

```bash
uvicorn main:app --port 8000
```

Interactive OpenAPI docs are served at `http://127.0.0.1:8000/docs`.

Serve the browser client (in terminal 2, from inside `web/`):

```bash
cd web
python -m http.server 5500
```

Open `http://localhost:5500` in your browser (use `localhost`, not `127.0.0.1`, because CORS allows `http://localhost:5500`).

Optional Part A SQL reports check:

```bash
python -c "import sqlite3; conn=sqlite3.connect('seatdesk.db'); blocks=[b.strip() for b in open('sql/reports.sql').read().split(';') if b.strip()]; [print(f'=== R{i} ===\n' + ' | '.join([d[0] for d in c.description]) + '\n' + '\n'.join(' | '.join(str(x) for x in r) for r in c.fetchall())) for i, b in enumerate(blocks, 1) for c in [conn.execute(b)]]"
```

## 2. Configuration

Settings are loaded from `.env` via `python-dotenv` (`.env` is gitignored; `.env.example` provides runnable defaults):

| Key | Default (`.env.example`) | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./seatdesk.db` | SQLAlchemy connection string. Defaults to local SQLite file `seatdesk.db` when unset. |
| `JWT_SECRET` | `seatdesk-dev-secret-key-at-least-32-chars-long` | HS256 signing key (at least 32 characters for PyJWT). Development-only placeholder. |
| `JWT_EXPIRE_MINUTES` | `60` | JWT lifetime in minutes, evaluated against the UTC wall clock (`datetime.now(timezone.utc)`). |
| `LLM_MODE` | `mock` | Natural-language parser mode (`mock` uses `mock_llm.py` offline with no key or network). |
| `GEMINI_API_KEY` | *(blank)* | Optional API key used only when `LLM_MODE=gemini`. Never commit real keys. |

- **Switching to a hosted PostgreSQL database:** Install `psycopg[binary]` or `psycopg2-binary`, set `DATABASE_URL` in `.env` (for example `postgresql+psycopg://user:pass@host:5432/dbname`), and run `python load_seed.py`. Because `load_seed.py` inserts explicit `id` values, PostgreSQL sequences must be advanced after seeding (`load_seed.py` executes this automatically on PostgreSQL, or run manually per table):
  ```sql
  SELECT setval(pg_get_serial_sequence('users', 'id'), (SELECT MAX(id) FROM users));
  ```
  (Repeat for `routes`, `trips`, `bookings`, and `ledger`.)
- **Switching to a hosted LLM:** Install `google-genai`, set `LLM_MODE=gemini`, and set `GEMINI_API_KEY` in `.env` (kept out of git). All graded checkpoints run in default `LLM_MODE=mock`.

## 3. Endpoint table

| Method and path | Allowed role(s) | Success | Failure statuses |
|---|---|---|---|
| `GET /health` | Anyone | `200` `{"status": "ok"}` | — |
| `POST /auth/register` | Anyone | `201` `{"access_token", "token_type"}` | `400` duplicate email; `422` missing field or password `<8` chars / `>72` bytes |
| `POST /auth/login` | Anyone | `200` `{"access_token", "token_type"}` | `401` `Wrong email or password` (unknown email, wrong password, or `>72` bytes) |
| `GET /auth/me` | Any signed-in user | `200` `{id, email, full_name, role}` | `401` missing, invalid, tampered, or expired token |
| `GET /trips` | Anyone | `200` paged upcoming trips (`items, total, page, limit`) | `422` invalid query parameters (`max_fare <= 0`, `limit > 50`, `page < 1`) |
| `GET /trips/{trip_id}` | Anyone | `200` trip object (including departed) | `404` unknown trip |
| `POST /bookings` | `passenger` | `201` held booking (`notifications.log` written after response) | `400` departed trip or insufficient seats; `401` unauthenticated; `403` non-passenger; `404` unknown trip; `422` `seats` outside `1..6` |
| `GET /bookings` | `passenger` (own), `operator` (all) | `200` paged bookings (`items, total, page, limit`) | `401` unauthenticated; `403` `conductor` |
| `POST /bookings/{booking_id}/pay` | `passenger` (owner) | `200` confirmed booking + `charge` ledger row | `400` not `held`; `401` unauthenticated; `403` non-passenger or not owner; `404` unknown booking |
| `PATCH /bookings/{booking_id}/status` | `operator`, `conductor` | `200` updated booking (`confirmed -> boarded -> completed`) | `400` invalid status transition; `401` unauthenticated; `403` `passenger`; `404` unknown booking; `422` status other than `boarded` or `completed` |
| `POST /bookings/{booking_id}/cancel` | `passenger` (owner) | `200` `{"id", "status": "cancelled", "refund_inr"}` | `400` not `held`/`confirmed`; `401` unauthenticated; `403` non-passenger or not owner; `404` unknown booking |
| `GET /operator/summary` | `operator` | `200` `{revenue_inr, bookings_by_status, busiest_route, busiest_route_seats}` | `401` unauthenticated; `403` `passenger` or `conductor` |
| `POST /operator/release-stale-holds` | `operator` | `200` `{"released", "booking_ids"}` | `401` unauthenticated; `403` `passenger` or `conductor` |
| `GET /routes/{route_id}/timetable` | Anyone | `200` merged list `[{trip_id, operator, departure_at}]` | `404` unknown route; `422` missing `operator_a` or `operator_b` |
| `POST /ai/search` | Anyone | `200` `{parsed, total, trips}` (first 5 matches) | `422` invalid body; `502` empty or invalid model reply |
| `GET /advisories/search` | Anyone | `200` top `top_k` `[{id, title, score}]` | `422` `q` missing / `<3` chars or `top_k` outside `1..8` |

## 4. Algorithms

| Function | Time Complexity | Measured Work (50 Seeded Trips) | Notes |
|---|---|---|---|
| `merge_sorted(a, b, key=...)` | O(n + m) | — | Two-pointer single pass; ties take from `a` first. |
| `second_highest_fare(fares)` | O(n) | `second_highest_fare(fares) = 1500` | Single pass tracking largest and second-largest distinct values. |
| `duplicate_bookings(bookings)` | O(n) avg (+ output sort) | `[(6, 15), (15, 48), (18, 47), (20, 43)]` | Single pass counting `(passenger_id, trip_id)` pairs in a dictionary. |
| `pairs_for_budget_nested(fares, budget)` | O(n^2) | `1225` comparisons (50 * 49 / 2) | Nested loops over all index pairs `i < j`. |
| `pairs_for_budget_hashed(fares, budget)` | O(n) avg (+ short result sort) | `50` dictionary lookups | One hash-map lookup per fare for `budget - fare`. |

A Python dictionary lookup takes O(1) average time because the key is hashed directly to a table slot rather than scanning earlier elements, so lookup cost does not grow with the length of the list.

## 5. Verification log

### Part A — Seed & SQL Reports (`R1`–`R5`)

`python seed_data.py`:

```text
{'users': 20, 'routes': 10, 'trips': 50, 'bookings': 110, 'ledger': 102}
```

`python load_seed.py` (twice consecutively):

```text
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
```

`R1` — Route bookings, seats, and `amount_inr` (excluding `cancelled`, 10 rows):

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

`R2` — Bus types with summed non-cancelled `amount_inr > 60000` (2 rows):

```text
bus_type | amount_inr
AC Sleeper | 70000
AC Seater | 67750
```

`R3` — Trips with zero bookings of any status (4 rows):

```text
id | origin | destination | bookings
13 | Bengaluru | Hyderabad | 0
17 | Hyderabad | Bengaluru | 0
20 | Hyderabad | Bengaluru | 0
50 | Hyderabad | Pune | 0
```

**R3 interpretation:** An `INNER JOIN` between `trips` and `bookings` would return **46** of the 50 trips (only the trips that have at least one booking). Using `COUNT(*)` instead of `COUNT(b.id)` in `R3` would report **1** for each of the four empty trips, because `LEFT JOIN` emits one `NULL`-padded row for every unbooked trip and `COUNT(*)` counts rows whereas `COUNT(b.id)` ignores `NULL` values.

`R4` — Stale `held` bookings created before `2026-12-01 08:45:00` (12 rows):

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

`R5` — Ledger totals by `entry_type` (2 rows):

```text
entry_type | entries | amount_inr
charge | 90 | 195670
refund | 12 | 12965
```

### Part B — Walkthrough (`W01`–`W28`), Tampered Token & CORS Evidence

```text
W01: GET /health -> 200 {'status': 'ok'}
W02: POST /auth/login (aarav@mail.test, wrong password) -> 401 {'detail': 'Wrong email or password'}
     POST /auth/login (unknown email / >72-byte password) -> 401 {'detail': 'Wrong email or password'}
W03: GET /auth/me (aarav) -> 200 {'id': 5, 'email': 'aarav@mail.test', 'full_name': 'Aarav Rao', 'role': 'passenger'} (no password_hash)
W04: GET /auth/me (no token) -> 401 {'detail': 'Not authenticated'}
W05: POST /auth/register (new.user@mail.test) -> 201 {'token_type': 'bearer', 'access_token': '<redacted>'}
W06: POST /auth/register (new.user@mail.test again) -> 400 {'detail': 'Email already registered'}
W07: POST /auth/register (password "short") -> 422; (>72 bytes) -> 422
W08: GET /trips -> 200 total=40, page=1, limit=10, ids=[2, 3, 4, 5, 7, 8, 9, 10, 12, 13], X-Process-Time=0.008987,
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

Tampered JWT checks:
GET /auth/me with altered JWT payload (role="operator") -> 401 {'detail': 'Invalid or expired token'}
GET /auth/me with altered JWT signature -> 401 {'detail': 'Invalid or expired token'}

Live CORS preflight checks (uvicorn main:app --port 8000):
OPTIONS /bookings (Origin: http://localhost:5500, Access-Control-Request-Method: POST)
  -> 200, access-control-allow-origin: http://localhost:5500
OPTIONS /bookings (Origin: http://evil.test, Access-Control-Request-Method: POST)
  -> 400, (no access-control-allow-origin header)
```

### Part C — Algorithms, Timetable, AI Search & Advisory Search (`C1`–`C4`)

```text
C1:
merge_sorted([360, 540, 1320], [375, 540, 900]) = [360, 375, 540, 540, 900, 1320]
merge_sorted([], [5]) = [5]
merge_sorted([(1, 'a'), (2, 'a')], [(1, 'b'), (2, 'b')], key=lambda t: t[0]) = [(1, 'a'), (1, 'b'), (2, 'a'), (2, 'b')]
second_highest_fare([920, 700, 920, 690, 700]) = 700; ([500, 500]) = None; ([]) = None
second_highest_fare(50 seeded fares) = 1500
duplicate_bookings(110 seeded bookings) = [(6, 15), (15, 48), (18, 47), (20, 43)]
budget=1000 pairs: [(0, 25), (2, 24), (23, 42), (27, 42)] (nested comparisons=1225, hashed lookups=50)
budget=1500 pairs: [(0, 34), (2, 33), (17, 29), (20, 30), (20, 43), (25, 40), (35, 45), (35, 47), (42, 44), (45, 46), (46, 47)] (nested comparisons=1225, hashed lookups=50)

C2:
GET /routes/1/timetable?operator_a=Coastline+Express&operator_b=Highway+Kings
  -> 200 [2, 3, 4, 5] (Highway Kings 2026-12-01 18:00:00, Coastline Express 2026-12-02 06:15:00, Highway Kings 2026-12-02 21:45:00, Coastline Express 2026-12-03 10:00:00)
GET /routes/1/timetable?operator_a=Highway+Kings&operator_b=Coastline+Express -> 200 identical list
GET /routes/1/timetable?operator_a=Highway+Kings&operator_b=Nobody -> 200 [2, 4]
GET /routes/999/timetable?operator_a=Highway+Kings&operator_b=Coastline+Express -> 404
GET /routes/1/timetable?operator_a=Highway+Kings -> 422

C3 (LLM_MODE unset -> mock):
"Pune to Goa under 800" -> 200 parsed={'origin': 'Pune', 'destination': 'Goa', 'max_fare_inr': 800, 'bus_type': None}, total=2, ids=[42, 43]
"I need an AC sleeper from Mumbai to Goa below INR 1,200" -> 200 parsed={'origin': 'Mumbai', 'destination': 'Goa', 'max_fare_inr': 1200, 'bus_type': 'AC Sleeper'}, total=0, ids=[]
"non ac bus Hyderabad to Pune" -> 200 parsed={'origin': 'Hyderabad', 'destination': 'Pune', 'max_fare_inr': None, 'bus_type': 'Non-AC Seater'}, total=2, ids=[47, 48]
"anything leaving Chennai" -> 200 parsed={'origin': 'Chennai', 'destination': None, 'max_fare_inr': None, 'bus_type': None}, total=4, ids=[7, 8, 9, 10]
"cheap bus to Bengaluru within 600 rupees" -> 200 parsed={'origin': None, 'destination': 'Bengaluru', 'max_fare_inr': 600, 'bus_type': None}, total=3, ids=[8, 9, 10]
"hello there" -> 502
"Delhi to Jaipur under 500" -> 502

C4:
cosine_similarity([1, 0], [1, 0]) = 1.0
cosine_similarity([1, 0], [0, 1]) = 0.0
cosine_similarity([0, 0], [1, 1]) = 0.0
cosine_similarity([1, 2, 3], [2, 4, 6]) = 1.0
cosine_similarity([1, 1, 0], [1, 0, 1]) = 0.5 (within abs_tol=1e-9)
GET /advisories/search?q=refund+for+cancelling+a+ticket&top_k=3 -> [(1, 'Cancellation and refund policy', 0.4042), (3, 'Boarding time', 0.3397), (8, 'Delayed departure', 0.2981)]
GET /advisories/search?q=luggage+kg+allowance&top_k=3 -> [(2, 'Luggage allowance', 0.6236), (6, 'Rest stops', 0.2722), (3, 'Boarding time', 0.2265)]
GET /advisories/search?q=pay+seat+hold+within+minutes&top_k=3 -> [(5, 'Seat hold timer', 0.6025), (7, 'Child fares', 0.2683), (3, 'Boarding time', 0.2631)]
GET /advisories/search?q=child+ticket&top_k=3 -> [(7, 'Child fares', 0.4243), (3, 'Boarding time', 0.2774), (8, 'Delayed departure', 0.1826)]
GET /advisories/search?q=ab -> 422
```

### Part D — Browser Client Checkpoints (`F1`–`F10`, Fresh DB, Chrome on `http://localhost:5500`)

```text
F1: Opened http://localhost:5500 -> 10 .trip-card elements; #message = "40 trips found";
    navbar computed display=flex, justifyContent=space-between; #trip-list display=grid, gap=16px.
F2: origin="Pune", destination="Goa", submit -> 4 .trip-card elements; #message = "4 trips found";
    request made: GET http://127.0.0.1:8000/trips?origin=Pune&destination=Goa;
    first card <h3> = "Pune to Goa".
F3: max-fare="abc", submit -> #message = "Max fare must be a positive whole number";
    max-fare="0", submit -> #message = "Max fare must be a positive whole number";
    0 network requests sent.
F4: origin="", destination="", max-fare="600", submit -> #message = "12 trips found"; 10 .trip-card elements.
F5: origin="Delhi", others empty, submit -> 0 .trip-card elements;
    one .empty element reading "No trips found"; #message = "0 trips found".
F6: origin="Pune", destination="Goa", submit, click first .book-btn while signed out
    -> #message = "Please log in first"; 0 booking requests sent.
F7: Sign in email="diya@mail.test", password="wrongpass"
    -> #message = "Wrong email or password"; seatdesk_token absent in localStorage.
F8: Sign in email="diya@mail.test", password="SeatDesk@2026"
    -> #message = "Logged in as diya@mail.test"; seatdesk_token stored (JWT with 2 dots / 3 parts).
F9: Click first Pune -> Goa .book-btn (data-trip-id="42")
    -> after reload completes, #message remains "Seat held: booking #111, INR 620".
F10: First Pune -> Goa card seats left changed from "41 seats left" to "40 seats left"
     (#message still "Seat held: booking #111, INR 620").
```
