"""Repeatable seed loader for SeatDesk."""
import bcrypt
from sqlalchemy import text

import models  # noqa: F401 - register ORM models with Base.metadata
import seed_data
from db import Base, SessionLocal, engine
from models import Booking, Ledger, Route, Trip, User


def load() -> dict[str, int]:
    """Drop and recreate all tables, then load deterministic seed data."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    data = seed_data.build()
    password_bytes = data["demo_password"].encode("utf-8")

    with SessionLocal() as session:
        for row in data["users"]:
            password_hash = bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("utf-8")
            session.add(
                User(
                    id=row["id"],
                    email=row["email"],
                    password_hash=password_hash,
                    full_name=row["full_name"],
                    role=row["role"],
                )
            )
        session.flush()

        for row in data["routes"]:
            session.add(Route(**row))
        session.flush()

        for row in data["trips"]:
            session.add(Trip(**row))
        session.flush()

        for row in data["bookings"]:
            session.add(Booking(**row))
        session.flush()

        for row in data["ledger"]:
            session.add(Ledger(**row))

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
