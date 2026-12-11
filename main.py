"""FastAPI application and REST endpoints for SeatDesk."""
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from advisories import ADVISORIES
from algo import cosine_similarity, merge_sorted
from db import get_db
from llm_client import extract_trip_query
from mock_llm import mock_embed
from models import Booking, Ledger, Route, Trip, User
from schemas import (
    AdvisorySearchItem,
    AISearchRequest,
    AISearchResponse,
    BookingCreateRequest,
    BookingOut,
    BookingPageOut,
    BookingStatusUpdateRequest,
    CancelBookingOut,
    HealthOut,
    LoginRequest,
    OperatorSummaryOut,
    RegisterRequest,
    ReleaseStaleHoldsOut,
    TimetableItemOut,
    TokenResponse,
    TripOut,
    TripPageOut,
    UserOut,
)
from security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from seed_data import DESK_NOW

FMT = "%Y-%m-%d %H:%M:%S"
ACTIVE_BOOKING_STATUSES = ("held", "confirmed", "boarded", "completed")
NOTIFICATIONS_LOG_PATH = Path(__file__).resolve().parent / "notifications.log"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("seatdesk")

app = FastAPI(title="SeatDesk API", version="0.1.0")


def hours_until(departure_at: str, now: str) -> float:
    """Return hours remaining from `now` until `departure_at`."""
    return (datetime.strptime(departure_at, FMT) - datetime.strptime(now, FMT)).total_seconds() / 3600


def _append_notification(
    booking_id: int, trip_id: int, passenger_id: int, seats: int, amount_inr: int
) -> None:
    """Append a booking notification line after the HTTP response is sent."""
    with open(NOTIFICATIONS_LOG_PATH, "a", encoding="utf-8") as log_file:
        log_file.write(
            f"booking {booking_id}: trip={trip_id} passenger={passenger_id} "
            f"seats={seats} amount_inr={amount_inr} status=held\n"
        )


def _booked_seats_map(db: Session, trip_ids: list[int]) -> dict[int, int]:
    """Return a mapping of trip_id to currently occupied (non-cancelled) seats."""
    if not trip_ids:
        return {}
    rows = (
        db.query(Booking.trip_id, func.coalesce(func.sum(Booking.seats), 0))
        .filter(
            Booking.trip_id.in_(trip_ids),
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        )
        .group_by(Booking.trip_id)
        .all()
    )
    return {trip_id: int(seats_sum) for trip_id, seats_sum in rows}


def _trip_to_out(trip: Trip, booked_seats: int) -> TripOut:
    return TripOut(
        id=trip.id,
        origin=trip.route.origin,
        destination=trip.route.destination,
        operator=trip.operator,
        departure_at=trip.departure_at,
        bus_type=trip.bus_type,
        fare_inr=trip.fare_inr,
        seats_left=trip.total_seats - booked_seats,
    )


def _filtered_trips_query(
    db: Session,
    origin: str | None = None,
    destination: str | None = None,
    bus_type: str | None = None,
    max_fare: int | None = None,
):
    """Build a base SQLAlchemy query for upcoming trips with optional filters."""
    query = (
        db.query(Trip)
        .join(Route, Trip.route_id == Route.id)
        .options(joinedload(Trip.route))
        .filter(Trip.departure_at >= DESK_NOW)
    )
    if origin is not None:
        query = query.filter(func.lower(Route.origin) == origin.strip().lower())
    if destination is not None:
        query = query.filter(func.lower(Route.destination) == destination.strip().lower())
    if bus_type is not None:
        query = query.filter(func.lower(Trip.bus_type) == bus_type.strip().lower())
    if max_fare is not None:
        query = query.filter(Trip.fare_inr <= max_fare)
    return query


@app.middleware("http")
async def timing_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    response.headers["X-Process-Time"] = f"{elapsed:.6f}"
    logger.info("%s %s -> %s (%.6fs)", request.method, request.url.path, response.status_code, elapsed)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5500"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthOut)
def health_check():
    return HealthOut(status="ok")


@app.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    existing = db.query(User).filter(func.lower(User.email) == email).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )
    user = User(
        email=email,
        password_hash=hash_password(body.password),
        full_name=body.full_name.strip(),
        role="passenger",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenResponse(access_token=create_access_token(user.id, user.role))


@app.post("/auth/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    user = db.query(User).filter(func.lower(User.email) == email).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Wrong email or password",
        )
    return TokenResponse(access_token=create_access_token(user.id, user.role))


@app.get("/auth/me", response_model=UserOut)
def auth_me(current_user: User = Depends(get_current_user)):
    return current_user


@app.get("/trips", response_model=TripPageOut)
def list_trips(
    origin: str | None = None,
    destination: str | None = None,
    bus_type: str | None = None,
    max_fare: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    query = _filtered_trips_query(db, origin, destination, bus_type, max_fare)
    total = query.count()
    trips = (
        query.order_by(Trip.id.asc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    booked_map = _booked_seats_map(db, [t.id for t in trips])
    items = [_trip_to_out(t, booked_map.get(t.id, 0)) for t in trips]
    return TripPageOut(items=items, total=total, page=page, limit=limit)


@app.get("/trips/{trip_id}", response_model=TripOut)
def get_trip(trip_id: int, db: Session = Depends(get_db)):
    trip = db.query(Trip).options(joinedload(Trip.route)).filter(Trip.id == trip_id).first()
    if trip is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
    booked_map = _booked_seats_map(db, [trip.id])
    return _trip_to_out(trip, booked_map.get(trip.id, 0))


@app.post("/bookings", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def create_booking(
    body: BookingCreateRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    trip = db.get(Trip, body.trip_id)
    if trip is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
    if trip.departure_at < DESK_NOW:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot book a trip that has already departed",
        )
    booked_map = _booked_seats_map(db, [trip.id])
    seats_left = trip.total_seats - booked_map.get(trip.id, 0)
    if body.seats > seats_left:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Not enough seats available: {seats_left} seats are left",
        )

    booking = Booking(
        trip_id=trip.id,
        passenger_id=current_user.id,
        seats=body.seats,
        amount_inr=body.seats * trip.fare_inr,
        status="held",
        created_at=DESK_NOW,
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)

    background_tasks.add_task(
        _append_notification,
        booking.id,
        booking.trip_id,
        booking.passenger_id,
        booking.seats,
        booking.amount_inr,
    )
    return booking


@app.get("/bookings", response_model=BookingPageOut)
def list_bookings(
    booking_status: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(require_roles("passenger", "operator")),
    db: Session = Depends(get_db),
):
    query = db.query(Booking)
    if current_user.role == "passenger":
        query = query.filter(Booking.passenger_id == current_user.id)
    if booking_status is not None:
        query = query.filter(Booking.status == booking_status)

    total = query.count()
    items = (
        query.order_by(Booking.id.asc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    return BookingPageOut(items=items, total=total, page=page, limit=limit)


@app.post("/bookings/{booking_id}/pay", response_model=BookingOut)
def pay_booking(
    booking_id: int,
    current_user: User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.passenger_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only pay for your own booking",
        )
    if booking.status != "held":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only held bookings can be paid",
        )

    booking.status = "confirmed"
    db.add(Ledger(booking_id=booking.id, entry_type="charge", amount_inr=booking.amount_inr))
    db.commit()
    db.refresh(booking)
    return booking


@app.patch("/bookings/{booking_id}/status", response_model=BookingOut)
def update_booking_status(
    booking_id: int,
    body: BookingStatusUpdateRequest,
    current_user: User = Depends(require_roles("operator", "conductor")),
    db: Session = Depends(get_db),
):
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

    allowed_transitions = {
        "confirmed": "boarded",
        "boarded": "completed",
    }
    if allowed_transitions.get(booking.status) != body.status:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot move booking from {booking.status} to {body.status}",
        )

    booking.status = body.status
    db.commit()
    db.refresh(booking)
    return booking


@app.post("/bookings/{booking_id}/cancel", response_model=CancelBookingOut)
def cancel_booking(
    booking_id: int,
    current_user: User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    booking = db.query(Booking).options(joinedload(Booking.trip)).filter(Booking.id == booking_id).first()
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.passenger_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only cancel your own booking",
        )
    if booking.status not in ("held", "confirmed"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Booking with status {booking.status} cannot be cancelled",
        )

    refund_inr = 0
    if booking.status == "confirmed":
        h = hours_until(booking.trip.departure_at, DESK_NOW)
        if h >= 24:
            pct = 90
        elif h >= 12:
            pct = 50
        else:
            pct = 0
        refund_inr = booking.amount_inr * pct // 100
        if refund_inr > 0:
            db.add(Ledger(booking_id=booking.id, entry_type="refund", amount_inr=refund_inr))

    booking.status = "cancelled"
    db.commit()
    return CancelBookingOut(id=booking.id, status="cancelled", refund_inr=refund_inr)


@app.get("/operator/summary", response_model=OperatorSummaryOut)
def operator_summary(
    current_user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    charges = (
        db.query(func.coalesce(func.sum(Ledger.amount_inr), 0))
        .filter(Ledger.entry_type == "charge")
        .scalar()
    )
    refunds = (
        db.query(func.coalesce(func.sum(Ledger.amount_inr), 0))
        .filter(Ledger.entry_type == "refund")
        .scalar()
    )
    revenue_inr = int(charges or 0) - int(refunds or 0)

    status_rows = (
        db.query(Booking.status, func.count(Booking.id))
        .group_by(Booking.status)
        .all()
    )
    bookings_by_status = {row_status: int(cnt) for row_status, cnt in status_rows}

    route_row = (
        db.query(
            Route.origin,
            Route.destination,
            func.coalesce(func.sum(Booking.seats), 0).label("total_seats"),
        )
        .join(Trip, Trip.route_id == Route.id)
        .join(Booking, Booking.trip_id == Trip.id)
        .filter(Booking.status.in_(ACTIVE_BOOKING_STATUSES))
        .group_by(Route.id, Route.origin, Route.destination)
        .order_by(func.sum(Booking.seats).desc(), Route.id.asc())
        .first()
    )
    if route_row is None:
        busiest_route = ""
        busiest_route_seats = 0
    else:
        busiest_route = f"{route_row.origin} to {route_row.destination}"
        busiest_route_seats = int(route_row.total_seats)

    return OperatorSummaryOut(
        revenue_inr=revenue_inr,
        bookings_by_status=bookings_by_status,
        busiest_route=busiest_route,
        busiest_route_seats=busiest_route_seats,
    )


@app.post("/operator/release-stale-holds", response_model=ReleaseStaleHoldsOut)
def release_stale_holds(
    current_user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    cutoff = (datetime.strptime(DESK_NOW, FMT) - timedelta(minutes=15)).strftime(FMT)
    stale_bookings = (
        db.query(Booking)
        .filter(Booking.status == "held", Booking.created_at < cutoff)
        .order_by(Booking.id.asc())
        .all()
    )
    booking_ids = [b.id for b in stale_bookings]
    for booking in stale_bookings:
        booking.status = "cancelled"
    db.commit()
    return ReleaseStaleHoldsOut(released=len(booking_ids), booking_ids=booking_ids)


@app.get("/routes/{route_id}/timetable", response_model=list[TimetableItemOut])
def route_timetable(
    route_id: int,
    operator_a: str = Query(...),
    operator_b: str = Query(...),
    db: Session = Depends(get_db),
):
    route = db.get(Route, route_id)
    if route is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")

    trips = (
        db.query(Trip)
        .filter(Trip.route_id == route_id, Trip.departure_at >= DESK_NOW)
        .order_by(Trip.departure_at.asc(), Trip.id.asc())
        .all()
    )
    op_a_lower = operator_a.strip().lower()
    op_b_lower = operator_b.strip().lower()
    list_a = [
        TimetableItemOut(trip_id=t.id, operator=t.operator, departure_at=t.departure_at)
        for t in trips
        if t.operator.lower() == op_a_lower
    ]
    list_b = [
        TimetableItemOut(trip_id=t.id, operator=t.operator, departure_at=t.departure_at)
        for t in trips
        if t.operator.lower() == op_b_lower
    ]
    return merge_sorted(list_a, list_b, key=lambda item: item.departure_at)


@app.post("/ai/search", response_model=AISearchResponse)
def ai_search(body: AISearchRequest, db: Session = Depends(get_db)):
    try:
        parsed = extract_trip_query(body.query)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not parse trip search request: {exc}",
        ) from exc

    query = _filtered_trips_query(
        db,
        origin=parsed.origin,
        destination=parsed.destination,
        bus_type=parsed.bus_type,
        max_fare=parsed.max_fare_inr,
    )
    total = query.count()
    trips = query.order_by(Trip.id.asc()).limit(5).all()
    booked_map = _booked_seats_map(db, [t.id for t in trips])
    items = [_trip_to_out(t, booked_map.get(t.id, 0)) for t in trips]
    return AISearchResponse(parsed=parsed, total=total, trips=items)


@app.get("/advisories/search", response_model=list[AdvisorySearchItem])
def search_advisories(
    q: str = Query(..., min_length=3),
    top_k: int = Query(default=3, ge=1, le=8),
):
    query_vec = mock_embed(q)
    scored: list[AdvisorySearchItem] = []
    for adv in ADVISORIES:
        adv_vec = mock_embed(f"{adv['title']} {adv['text']}")
        score = round(cosine_similarity(query_vec, adv_vec), 4)
        scored.append(AdvisorySearchItem(id=adv["id"], title=adv["title"], score=score))

    scored.sort(key=lambda item: (-item.score, item.id))
    return scored[:top_k]
