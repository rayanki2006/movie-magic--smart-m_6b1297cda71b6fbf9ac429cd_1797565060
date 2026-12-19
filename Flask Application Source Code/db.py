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
from decimal import Decimal
import boto3
import hashlib
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key,Attr

from config import Config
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
    email = email.lower()

    if Config.MM_STORAGE == "dynamodb":
        return _find_dynamo_user(email)

    return _load("users.json").get(email)

def _users_table():
    dynamodb = boto3.resource(
        "dynamodb",
        region_name=Config.AWS_REGION
    )
    return dynamodb.Table(Config.USERS_TABLE)

def _seatlocks_table():
    dynamodb = boto3.resource(
        "dynamodb",
        region_name=Config.AWS_REGION
    )
    return dynamodb.Table(Config.SEATLOCKS_TABLE)


def _bookings_table():
    dynamodb = boto3.resource(
        "dynamodb",
        region_name=Config.AWS_REGION
    )
    return dynamodb.Table(Config.BOOKINGS_TABLE)

def _booking_from_item(item):
    return {
        "booking_id": item["BookingID"],
        "user_email": item["UserEmail"],
        "show_id": item["ShowID"],
        "movie_id": item["MovieID"],
        "movie_title": item["MovieTitle"],
        "theatre": item["Theatre"],
        "city": item["City"],
        "date": item["Date"],
        "time_label": item["TimeLabel"],
        "starts_at": item["StartsAt"],
        "seats": item["Seats"],
        "subtotal": float(item["Subtotal"]),
        "gst": float(item["GST"]),
        "total": float(item["Total"]),
        "status": item["Status"],
        "created_at": item["CreatedAt"],
        "cancelled_at": item.get("CancelledAt")
    }

def _get_show_locks(show_id):
    response = _seatlocks_table().query(
        KeyConditionExpression=Key("ShowID").eq(show_id)
    )

    locks = response.get("Items", [])

    while "LastEvaluatedKey" in response:
        response = _seatlocks_table().query(
            KeyConditionExpression=Key("ShowID").eq(show_id),
            ExclusiveStartKey=response["LastEvaluatedKey"]
        )
        locks.extend(response.get("Items", []))

    return locks

def _find_dynamo_user(email):
    response = _users_table().query(
        IndexName="EmailIndex",
        KeyConditionExpression=Key("Email").eq(email),
        Limit=1
    )

    items = response.get("Items", [])

    if not items:
        return None

    item = items[0]

    return {
        "email": item["Email"],
        "name": item["Name"],
        "city": item.get("City", ""),
        "password_hash": item["PasswordHash"],
        "created_at": item["CreatedAt"]
    }

def create_user(name, email, password_hash, city):
    """Create a user. Returns the new user, or None if email exists."""
    email = email.lower()

    if Config.MM_STORAGE == "dynamodb":
        table = _users_table()

        user_id = hashlib.sha256(email.encode()).hexdigest()

        item = {
            "UserID": user_id,
            "Email": email,
            "Name": name,
            "City": city,
            "PasswordHash": password_hash,
            "CreatedAt": _now_iso()
        }

        try:
            table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(UserID)"
            )
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return None
            raise

        return _find_dynamo_user(email)

    with _lock:
        users = _load("users.json")

        if email in users:
            return None

        user = {
            "email": email,
            "name": name,
            "city": city,
            "password_hash": password_hash,
            "created_at": _now_iso()
        }

        users[email] = user
        _save("users.json", users)

        return user


def update_user(email, name, city):
    email = email.lower()

    if Config.MM_STORAGE == "dynamodb":
        table = _users_table()
        existing = table.query(
            IndexName="EmailIndex",
            KeyConditionExpression=Key("Email").eq(email),
            Limit=1
        ).get("Items", [])

        if not existing:
            return None

        user_id = existing[0]["UserID"]

        table.update_item(
            Key={"UserID": user_id},
            UpdateExpression="SET #n = :n, #c = :c",
            ExpressionAttributeNames={
                "#n": "Name",
                "#c": "City"
            },
            ExpressionAttributeValues={
                ":n": name,
                ":c": city
            }
        )

        return _find_dynamo_user(email)

    with _lock:
        users = _load("users.json")
        user = users.get(email)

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

    if Config.MM_STORAGE == "dynamodb":
        response = _bookings_table().query(
            IndexName="ShowIDIndex",
            KeyConditionExpression=Key("ShowID").eq(show_id)
        )

        bookings = response.get("Items", [])

        while "LastEvaluatedKey" in response:
            response = _bookings_table().query(
                IndexName="ShowIDIndex",
                KeyConditionExpression=Key("ShowID").eq(show_id),
                ExclusiveStartKey=response["LastEvaluatedKey"]
            )
            bookings.extend(response.get("Items", []))

        return {
            seat
            for booking in bookings
            if booking["Status"] == "CONFIRMED"
            for seat in booking["Seats"]
        }

    return _confirmed_seats(_load("bookings.json"), show_id)

def held_seats(show_id, exclude_email=None):
    """Seats other users are holding right now (expired holds are ignored)."""

    now = time.time()
    skip = (exclude_email or "").lower()

    if Config.MM_STORAGE == "dynamodb":
        locks = _get_show_locks(show_id)

        return {
            lock["SeatID"]
            for lock in locks
            if lock["ExpiresAt"] > now
            and lock["UserEmail"].lower() != skip
        }

    out = set()
    for h in _load("holds.json").values():
        if h["show_id"] == show_id and h["expires_at"] > now and h["user_email"] != skip:
            out |= set(h["seats"])

    return out


def create_hold(user_email, show_id, seats, ttl):
    """Reserve seats for ttl seconds."""

    email = user_email.lower()
    now = int(time.time())

    if Config.MM_STORAGE == "dynamodb":

        # Get confirmed seats
        blocked = taken_seats(show_id)

        # Get existing seat locks
        locks = _get_show_locks(show_id)

        # Block seats held by other users
        for lock in locks:
            if lock["ExpiresAt"] > now and lock["UserEmail"].lower() != email:
                blocked.add(lock["SeatID"])

        # Check whether requested seats are available
        conflicts = sorted(set(seats) & blocked, key=_seat_key)

        if conflicts:
            return None, conflicts

        table = _seatlocks_table()
        hold_id = uuid.uuid4().hex[:12]
        expires_at = now + ttl

        # Remove this user's previous locks for this show
        for lock in locks:
            if lock["UserEmail"].lower() == email:
                table.delete_item(
                    Key={
                        "ShowID": show_id,
                        "SeatID": lock["SeatID"]
                    },
                    ConditionExpression="HoldID = :h",
                    ExpressionAttributeValues={
                        ":h": lock["HoldID"]
                    }
                )

        acquired = []

        # Create a lock for each requested seat
        for seat in seats:
            try:
                table.put_item(
                    Item={
                        "ShowID": show_id,
                        "SeatID": seat,
                        "HoldID": hold_id,
                        "UserEmail": email,
                        "ExpiresAt": expires_at
                    },
                    ConditionExpression=(
                        "attribute_not_exists(SeatID) OR ExpiresAt <= :now"
                    ),
                    ExpressionAttributeValues={
                        ":now": now
                    }
                )

                acquired.append(seat)

            except ClientError as e:
                if e.response["Error"]["Code"] == "ConditionalCheckFailedException":

                    # Remove locks created by this incomplete hold
                    for acquired_seat in acquired:
                        table.delete_item(
                            Key={
                                "ShowID": show_id,
                                "SeatID": acquired_seat
                            },
                            ConditionExpression="HoldID = :h",
                            ExpressionAttributeValues={
                                ":h": hold_id
                            }
                        )

                    return None, [seat]

                raise

        hold = {
            "hold_id": hold_id,
            "user_email": email,
            "show_id": show_id,
            "seats": list(seats),
            "expires_at": expires_at
        }

        return hold, None

    # Original local JSON logic
    with _lock:
        holds = {
            k: v for k, v in _load("holds.json").items()
            if v["expires_at"] > time.time()
        }

        mine = {
            k for k, v in holds.items()
            if v["user_email"] == email and v["show_id"] == show_id
        }

        blocked = _confirmed_seats(_load("bookings.json"), show_id)

        for k, v in holds.items():
            if k not in mine and v["show_id"] == show_id:
                blocked |= set(v["seats"])

        conflicts = sorted(set(seats) & blocked, key=_seat_key)

        if conflicts:
            return None, conflicts

        for k in mine:
            del holds[k]

        hold = {
            "hold_id": uuid.uuid4().hex[:12],
            "user_email": email,
            "show_id": show_id,
            "seats": list(seats),
            "expires_at": time.time() + ttl
        }

        holds[hold["hold_id"]] = hold
        _save("holds.json", holds)

        return hold, None


def get_hold(hold_id, user_email):
    """The user's hold if it exists and has not expired, else None."""

    if Config.MM_STORAGE == "dynamodb":
        response = _seatlocks_table().scan(
            FilterExpression=(
                Attr("HoldID").eq(hold_id) &
                Attr("UserEmail").eq(user_email.lower())
            )
        )

        locks = response.get("Items", [])

        while "LastEvaluatedKey" in response:
            response = _seatlocks_table().scan(
                FilterExpression=(
                    Attr("HoldID").eq(hold_id) &
                    Attr("UserEmail").eq(user_email.lower())
                ),
                ExclusiveStartKey=response["LastEvaluatedKey"]
            )
            locks.extend(response.get("Items", []))

        now = int(time.time())
        locks = [lock for lock in locks if lock["ExpiresAt"] > now]

        if not locks:
            return None

        return {
            "hold_id": hold_id,
            "user_email": user_email.lower(),
            "show_id": locks[0]["ShowID"],
            "seats": [lock["SeatID"] for lock in locks],
            "expires_at": float(locks[0]["ExpiresAt"])
        }

    hold = _load("holds.json").get(hold_id)

    if hold and hold["user_email"] == user_email.lower() and hold["expires_at"] > time.time():
        return hold

    return None


def release_hold(hold_id, user_email):
    """Release all seats belonging to the user's hold."""

    if Config.MM_STORAGE == "dynamodb":
        response = _seatlocks_table().scan(
            FilterExpression=(
                Attr("HoldID").eq(hold_id) &
                Attr("UserEmail").eq(user_email.lower())
            )
        )

        locks = response.get("Items", [])

        while "LastEvaluatedKey" in response:
            response = _seatlocks_table().scan(
                FilterExpression=(
                    Attr("HoldID").eq(hold_id) &
                    Attr("UserEmail").eq(user_email.lower())
                ),
                ExclusiveStartKey=response["LastEvaluatedKey"]
            )
            locks.extend(response.get("Items", []))

        for lock in locks:
            _seatlocks_table().delete_item(
                Key={
                    "ShowID": lock["ShowID"],
                    "SeatID": lock["SeatID"]
                },
                ConditionExpression="HoldID = :h",
                ExpressionAttributeValues={
                    ":h": hold_id
                }
            )

        return

    with _lock:
        holds = _load("holds.json")
        hold = holds.get(hold_id)

        if hold and hold["user_email"] == user_email.lower():
            del holds[hold_id]
            _save("holds.json", holds)

def confirm_hold(hold_id, user_email, show, pricing):
    """Turn a live hold into a confirmed booking."""

    email = user_email.lower()

    if Config.MM_STORAGE == "dynamodb":

        # Retrieve the user's active hold
        hold = get_hold(hold_id, email)

        if not hold:
            return None

        # Make sure every seat still belongs to this hold
        locks = _get_show_locks(hold["show_id"])
        now = int(time.time())

        valid_seats = {
            lock["SeatID"]
            for lock in locks
            if lock["HoldID"] == hold_id
            and lock["UserEmail"].lower() == email
            and lock["ExpiresAt"] > now
        }

        if set(hold["seats"]) != valid_seats:
            return None

        # Check whether any seat is already confirmed
        if taken_seats(hold["show_id"]) & set(hold["seats"]):
            return None

        booking_id = "MM" + uuid.uuid4().hex[:8].upper()
        created_at = _now_iso()

        record = {
            "booking_id": booking_id,
            "user_email": email,
            "show_id": show["show_id"],
            "movie_id": show["movie_id"],
            "movie_title": show["movie_title"],
            "theatre": show["theatre"],
            "city": show["city"],
            "date": show["date"],
            "time_label": show["time_label"],
            "starts_at": show["starts_at"].isoformat(),
            "seats": list(hold["seats"]),
            "subtotal": pricing["subtotal"],
            "gst": pricing["gst"],
            "total": pricing["total"],
            "status": "CONFIRMED",
            "created_at": created_at,
            "cancelled_at": None
        }

        # Convert the record into DynamoDB attribute names
        item = {
            "BookingID": booking_id,
            "UserEmail": email,
            "ShowID": show["show_id"],
            "CreatedAt": created_at,
            "MovieID": show["movie_id"],
            "MovieTitle": show["movie_title"],
            "Theatre": show["theatre"],
            "City": show["city"],
            "Date": show["date"],
            "TimeLabel": show["time_label"],
            "StartsAt": record["starts_at"],
            "Seats": list(hold["seats"]),
            "Subtotal": Decimal(str(pricing["subtotal"])),
            "GST": Decimal(str(pricing["gst"])),
            "Total": Decimal(str(pricing["total"])),
            "Status": "CONFIRMED",
            "CancelledAt": None
        }

        # Save the confirmed booking
        _bookings_table().put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(BookingID)"
        )

        # Release the temporary seat locks
        release_hold(hold_id, email)

        return record

    # Original local JSON logic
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
            "booking_id": booking_id,
            "user_email": email,
            "show_id": show["show_id"],
            "movie_id": show["movie_id"],
            "movie_title": show["movie_title"],
            "theatre": show["theatre"],
            "city": show["city"],
            "date": show["date"],
            "time_label": show["time_label"],
            "starts_at": show["starts_at"].isoformat(),
            "seats": list(hold["seats"]),
            "subtotal": pricing["subtotal"],
            "gst": pricing["gst"],
            "total": pricing["total"],
            "status": "CONFIRMED",
            "created_at": _now_iso(),
            "cancelled_at": None
        }

        bookings[booking_id] = record
        del holds[hold_id]

        _save("bookings.json", bookings)
        _save("holds.json", holds)

        return record


# ---------- bookings ----------
def get_booking(booking_id):
    """Retrieve a booking using its booking ID."""

    if Config.MM_STORAGE == "dynamodb":
        response = _bookings_table().get_item(
            Key={"BookingID": booking_id.upper()}
        )

        item = response.get("Item")

        if not item:
            return None

        return _booking_from_item(item)

    return _load("bookings.json").get(booking_id.upper())

def bookings_for_user(email):
    """Retrieve all bookings belonging to a user."""

    if Config.MM_STORAGE == "dynamodb":
        response = _bookings_table().query(
            IndexName="UserEmailIndex",
            KeyConditionExpression=Key("UserEmail").eq(email.lower()),
            ScanIndexForward=False
        )

        items = response.get("Items", [])

        while "LastEvaluatedKey" in response:
            response = _bookings_table().query(
                IndexName="UserEmailIndex",
                KeyConditionExpression=Key("UserEmail").eq(email.lower()),
                ScanIndexForward=False,
                ExclusiveStartKey=response["LastEvaluatedKey"]
            )
            items.extend(response.get("Items", []))

        return [_booking_from_item(item) for item in items]

    mine = [
        b for b in _load("bookings.json").values()
        if b["user_email"] == email.lower()
    ]

    return sorted(mine, key=lambda b: b["created_at"], reverse=True)

def cancel_booking(booking_id, user_email):
    """Mark a confirmed booking as cancelled."""

    if Config.MM_STORAGE == "dynamodb":

        booking = get_booking(booking_id)

        if (
            not booking
            or booking["user_email"] != user_email.lower()
            or booking["status"] != "CONFIRMED"
        ):
            return None

        now = _now_iso()

        response = _bookings_table().update_item(
            Key={"BookingID": booking_id.upper()},
            UpdateExpression="SET #s = :status, CancelledAt = :now",
            ConditionExpression="#s = :confirmed AND UserEmail = :email",
            ExpressionAttributeNames={
                "#s": "Status"
            },
            ExpressionAttributeValues={
                ":status": "CANCELLED",
                ":confirmed": "CONFIRMED",
                ":email": user_email.lower(),
                ":now": now
            },
            ReturnValues="ALL_NEW"
        )

        return _booking_from_item(response["Attributes"])

    with _lock:
        bookings = _load("bookings.json")
        b = bookings.get(booking_id.upper())

        if not b or b["user_email"] != user_email.lower() or b["status"] != "CONFIRMED":
            return None

        b["status"], b["cancelled_at"] = "CANCELLED", _now_iso()
        _save("bookings.json", bookings)

        return b
