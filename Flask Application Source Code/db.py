"""Data layer for users and bookings.

Milestone 1 keeps them in local JSON files so the app runs without AWS.
Milestone 2 replaces the function bodies with boto3 calls; the names and return
values stay the same, so the routes do not change:
  Users    table: partition key `email`
  Bookings table: partition key `booking_id`; index on `user_email` and `show_id`
  Holds    table: partition key `hold_id`; DynamoDB TTL on `expires_at`

NOTE: the lock only protects ONE process. On EC2 with several Gunicorn workers,
protect seats with a DynamoDB conditional write instead.
"""
import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone

_DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
_lock = threading.Lock()


def _path(name):
    return os.path.join(os.environ.get("MM_DATA_DIR") or _DEFAULT_DIR, name)


def _load(name):
    path = _path(name)
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save(name, data):
    path = _path(name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


# ---------- users ----------
def get_user(email):
    return _load("users.json").get(email.lower())


def create_user(name, email, password_hash, city):
    """Create a user. Returns the new user, or None if the email already exists."""
    email = email.lower()
    with _lock:
        users = _load("users.json")
        if email in users:
            return None
        user = {"email": email, "name": name, "city": city,
                "password_hash": password_hash, "created_at": _now_iso()}
        users[email] = user
        _save("users.json", users)
        return user


def update_user(email, name, city):
    with _lock:
        users = _load("users.json")
        user = users.get(email.lower())
        if user is None:
            return None
        user["name"], user["city"] = name, city
        _save("users.json", users)
        return user


# ---------- seats: bookings + 5-minute holds ----------
def _confirmed_seats(bookings, show_id):
    return {s for b in bookings.values()
            if b["show_id"] == show_id and b["status"] == "CONFIRMED" for s in b["seats"]}


def _seat_key(seat_id):
    return (seat_id[0], int(seat_id[1:]))


def taken_seats(show_id):
    """Seats in confirmed bookings (cancelled bookings free their seats)."""
    return _confirmed_seats(_load("bookings.json"), show_id)


def held_seats(show_id, exclude_email=None):
    """Seats other users are holding right now (expired holds are ignored)."""
    now, skip, out = time.time(), (exclude_email or "").lower(), set()
    for h in _load("holds.json").values():
        if h["show_id"] == show_id and h["expires_at"] > now and h["user_email"] != skip:
            out |= set(h["seats"])
    return out


def create_hold(user_email, show_id, seats, ttl):
    """Reserve seats for `ttl` seconds.
    Returns (hold, None), or (None, [seats booked or held by someone else]).
    The user's own earlier hold on this show is replaced."""
    email, now = user_email.lower(), time.time()
    with _lock:
        holds = {k: v for k, v in _load("holds.json").items() if v["expires_at"] > now}
        mine = {k for k, v in holds.items() if v["user_email"] == email and v["show_id"] == show_id}
        blocked = _confirmed_seats(_load("bookings.json"), show_id)
        for k, v in holds.items():
            if k not in mine and v["show_id"] == show_id:
                blocked |= set(v["seats"])
        conflicts = sorted(set(seats) & blocked, key=_seat_key)
        if conflicts:
            return None, conflicts
        for k in mine:
            del holds[k]
        hold = {"hold_id": uuid.uuid4().hex[:12], "user_email": email, "show_id": show_id,
                "seats": list(seats), "expires_at": now + ttl}
        holds[hold["hold_id"]] = hold
        _save("holds.json", holds)
        return hold, None


def get_hold(hold_id, user_email):
    """The user's hold if it exists and has not expired, else None."""
    hold = _load("holds.json").get(hold_id)
    if hold and hold["user_email"] == user_email.lower() and hold["expires_at"] > time.time():
        return hold
    return None


def release_hold(hold_id, user_email):
    with _lock:
        holds = _load("holds.json")
        hold = holds.get(hold_id)
        if hold and hold["user_email"] == user_email.lower():
            del holds[hold_id]
            _save("holds.json", holds)


def confirm_hold(hold_id, user_email, show, pricing):
    """Turn a live hold into a confirmed booking. Returns None if the hold expired."""
    email = user_email.lower()
    with _lock:
        holds = _load("holds.json")
        hold = holds.get(hold_id)
        if not hold or hold["user_email"] != email or hold["expires_at"] <= time.time():
            return None
        bookings = _load("bookings.json")
        if _confirmed_seats(bookings, hold["show_id"]) & set(hold["seats"]):
            return None
        booking_id = "MM" + uuid.uuid4().hex[:8].upper()
        record = {
            "booking_id": booking_id, "user_email": email,
            "show_id": show["show_id"], "movie_id": show["movie_id"],
            "movie_title": show["movie_title"], "theatre": show["theatre"],
            "city": show["city"], "date": show["date"], "time_label": show["time_label"],
            "starts_at": show["starts_at"].isoformat(),
            "seats": list(hold["seats"]),
            "subtotal": pricing["subtotal"],
            "gst": pricing["gst"], "total": pricing["total"],
            "status": "CONFIRMED", "created_at": _now_iso(), "cancelled_at": None,
        }
        bookings[booking_id] = record
        del holds[hold_id]
        _save("bookings.json", bookings)
        _save("holds.json", holds)
        return record


# ---------- bookings ----------
def get_booking(booking_id):
    return _load("bookings.json").get(booking_id.upper())


def bookings_for_user(email):
    mine = [b for b in _load("bookings.json").values() if b["user_email"] == email.lower()]
    return sorted(mine, key=lambda b: b["created_at"], reverse=True)


def cancel_booking(booking_id, user_email):
    """Mark a confirmed booking as cancelled, which frees its seats."""
    with _lock:
        bookings = _load("bookings.json")
        b = bookings.get(booking_id.upper())
        if not b or b["user_email"] != user_email.lower() or b["status"] != "CONFIRMED":
            return None
        b["status"], b["cancelled_at"] = "CANCELLED", _now_iso()
        _save("bookings.json", bookings)
        return b
