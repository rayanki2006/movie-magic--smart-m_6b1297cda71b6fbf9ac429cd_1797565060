from datetime import datetime, timedelta, timezone
import db

email = "testuser@example.com"
show_id = "test-show-002"

show = {
    "show_id": show_id,
    "movie_id": "test-movie",
    "movie_title": "Test Movie",
    "theatre": "Test Theatre",
    "city": "Ballari",
    "date": "2026-12-19",
    "time_label": "06:00 PM",
    "starts_at": datetime.now(timezone.utc) + timedelta(days=1)
}

pricing = {
    "subtotal": 300.0,
    "gst": 54.0,
    "total": 354.0
}

print("1. Creating seat hold...")

hold, conflicts = db.create_hold(
    email,
    show_id,
    ["B1", "B2"],
    300
)

if not hold:
    print("Seat conflict:", conflicts)
    raise SystemExit

print("Hold created:", hold["hold_id"])

print("\n2. Confirming booking...")

booking = db.confirm_hold(
    hold["hold_id"],
    email,
    show,
    pricing
)

if not booking:
    print("Booking confirmation failed!")
    db.release_hold(hold["hold_id"], email)
    raise SystemExit

booking_id = booking["booking_id"]

print("Booking confirmed:", booking_id)

print("\n3. Retrieving booking...")

print(db.get_booking(booking_id))

print("\n4. Retrieving user booking history...")

print(db.bookings_for_user(email))

print("\n5. Checking taken seats...")

print(db.taken_seats(show_id))

print("\n6. Cancelling booking...")

cancelled = db.cancel_booking(booking_id, email)

print(cancelled)

print("\n7. Checking seats after cancellation...")

print(db.taken_seats(show_id))

print("\nTEST COMPLETED!")
print("Test Booking ID:", booking_id)