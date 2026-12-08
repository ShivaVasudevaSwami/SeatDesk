import bcrypt
from sqlalchemy import text

import seed_data
from db import Base, SessionLocal, engine
from models import Booking, Ledger, Route, Trip, User


def load():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    data = seed_data.build()
    password_bytes = data["demo_password"].encode("utf-8")

    with SessionLocal() as session:
        for u in data["users"]:
            pw_hash = bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("utf-8")
            session.add(
                User(
                    id=u["id"],
                    email=u["email"],
                    password_hash=pw_hash,
                    full_name=u["full_name"],
                    role=u["role"],
                )
            )
        session.flush()

        for r in data["routes"]:
            session.add(
                Route(
                    id=r["id"],
                    origin=r["origin"],
                    destination=r["destination"],
                    distance_km=r["distance_km"],
                )
            )
        session.flush()

        for t in data["trips"]:
            session.add(
                Trip(
                    id=t["id"],
                    route_id=t["route_id"],
                    operator=t["operator"],
                    departure_at=t["departure_at"],
                    bus_type=t["bus_type"],
                    fare_inr=t["fare_inr"],
                    total_seats=t["total_seats"],
                )
            )
        session.flush()

        for b in data["bookings"]:
            session.add(
                Booking(
                    id=b["id"],
                    trip_id=b["trip_id"],
                    passenger_id=b["passenger_id"],
                    seats=b["seats"],
                    amount_inr=b["amount_inr"],
                    status=b["status"],
                    created_at=b["created_at"],
                )
            )
        session.flush()

        for entry in data["ledger"]:
            session.add(
                Ledger(
                    booking_id=entry["booking_id"],
                    entry_type=entry["entry_type"],
                    amount_inr=entry["amount_inr"],
                )
            )
        session.commit()

        if engine.dialect.name == "postgresql":
            for table in ("users", "routes", "trips", "bookings", "ledger"):
                session.execute(
                    text(
                        f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM {table}), 1))"
                    )
                )
            session.commit()

    return {
        "users": len(data["users"]),
        "routes": len(data["routes"]),
        "trips": len(data["trips"]),
        "bookings": len(data["bookings"]),
        "ledger": len(data["ledger"]),
    }


if __name__ == "__main__":
    counts = load()
    print(
        f"loaded: users={counts['users']} routes={counts['routes']} "
        f"trips={counts['trips']} bookings={counts['bookings']} ledger={counts['ledger']}"
    )
