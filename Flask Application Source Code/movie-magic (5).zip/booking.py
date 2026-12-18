import time
from datetime import datetime, timedelta

from flask import (Blueprint, abort, flash, g, redirect,
                   render_template, request, url_for)

import catalog
import db
import notifications
from auth import login_required

bp = Blueprint("booking", __name__)


STATUS_FILTERS = ["all", "upcoming", "past", "cancelled"]


def decorate(b):
    """Add a display state (Upcoming / Completed / Cancelled) and whether it can be cancelled."""
    starts, now = datetime.fromisoformat(b["starts_at"]), catalog.now_ist()
    if b["status"] == "CANCELLED":
        state = "Cancelled"
    elif starts <= now:
        state = "Completed"
    else:
        state = "Upcoming"
    can_cancel = (state == "Upcoming"
                  and starts - now >= timedelta(hours=catalog.CANCEL_CUTOFF_HOURS))
    return dict(b, state=state, can_cancel=can_cancel)


@bp.route("/book/<show_id>", methods=["GET", "POST"])
@login_required
def seats(show_id):
    show = catalog.get_show(show_id)
    if show is None:
        flash("That show is no longer available. Pick another one.", "error")
        return redirect(url_for("movies.list_movies"))
    email, selected = g.user["email"], set()

    if request.method == "POST":
        chosen = set(request.form.getlist("seats"))
        if not chosen:
            error = "Select at least one seat."
        elif len(chosen) > catalog.MAX_SEATS:
            error = f"You can book up to {catalog.MAX_SEATS} seats at a time."
        elif not all(catalog.valid_seat(s) for s in chosen):
            error = "That seat selection isn't valid. Pick seats from the map."
        else:
            ordered = sorted(chosen, key=catalog.seat_sort_key)
            hold, conflicts = db.create_hold(email, show_id, ordered, catalog.HOLD_SECONDS)
            if hold:
                return redirect(url_for("booking.checkout", hold_id=hold["hold_id"]))
            error = (f"Seat {', '.join(conflicts)} {'is' if len(conflicts) == 1 else 'are'} no longer "
                     "available. Someone else booked or is holding it. Choose different seats.")
        selected = chosen
        flash(error, "error")

    unavailable = db.taken_seats(show_id)
    held = db.held_seats(show_id, exclude_email=email)
    return render_template("seats.html", show=show, rows=catalog.seat_rows(show),
                           legend=catalog.legend(show), unavailable=unavailable, held=held,
                           selected=selected - unavailable - held,
                           aisle_after=catalog.AISLE_AFTER, max_seats=catalog.MAX_SEATS,
                           gst_percent=catalog.GST_PERCENT)


def _live_hold(hold_id):
    """The user's unexpired hold and its show, or (None, None)."""
    hold = db.get_hold(hold_id, g.user["email"])
    show = catalog.get_show(hold["show_id"]) if hold else None
    if hold and show is None:
        db.release_hold(hold_id, g.user["email"])
    return (hold, show) if show else (None, None)


@bp.route("/checkout/<hold_id>")
@login_required
def checkout(hold_id):
    hold, show = _live_hold(hold_id)
    if not hold:
        flash("Your seat reservation expired. Please choose your seats again.", "error")
        return redirect(url_for("movies.list_movies"))
    return render_template("checkout.html", hold=hold, show=show,
                           pricing=catalog.price_booking(show, hold["seats"]),
                           categories={s: catalog.seat_category(s) for s in hold["seats"]},
                           seconds_left=max(0, int(hold["expires_at"] - time.time())),
                           gst_percent=catalog.GST_PERCENT, hold_minutes=catalog.HOLD_SECONDS // 60)


@bp.route("/checkout/<hold_id>/confirm", methods=["POST"])
@login_required
def confirm(hold_id):
    hold, show = _live_hold(hold_id)
    if not hold:
        flash("Your seat reservation expired. Please choose your seats again.", "error")
        return redirect(url_for("movies.list_movies"))
    booking = db.confirm_hold(hold_id, g.user["email"], show, catalog.price_booking(show, hold["seats"]))
    if booking is None:
        flash("Those seats could not be booked. Please choose your seats again.", "error")
        return redirect(url_for("booking.seats", show_id=show["show_id"]))
    try:
        notifications.send_booking_confirmation(booking, g.user)
    except Exception:   # a failed email must not undo a confirmed booking
        pass
    flash("Booking confirmed.", "success")
    return redirect(url_for("booking.details", booking_id=booking["booking_id"]))


@bp.route("/checkout/<hold_id>/release", methods=["POST"])
@login_required
def release(hold_id):
    hold = db.get_hold(hold_id, g.user["email"])
    db.release_hold(hold_id, g.user["email"])
    flash("Seats released.", "success")
    if hold:
        return redirect(url_for("booking.seats", show_id=hold["show_id"]))
    return redirect(url_for("movies.list_movies"))


@bp.route("/bookings")
@login_required
def history():
    q = request.args.get("q", "").strip().upper()
    status = request.args.get("status", "all")
    status = status if status in STATUS_FILTERS else "all"
    items = [decorate(b) for b in db.bookings_for_user(g.user["email"])]
    if q:
        items = [b for b in items if q in b["booking_id"]]
    wanted = {"upcoming": "Upcoming", "past": "Completed", "cancelled": "Cancelled"}
    if status != "all":
        items = [b for b in items if b["state"] == wanted[status]]
    return render_template("bookings.html", bookings=items, q=q, status=status,
                           filters=STATUS_FILTERS)


@bp.route("/bookings/<booking_id>")
@login_required
def details(booking_id):
    b = db.get_booking(booking_id)
    if b is None or b["user_email"] != g.user["email"]:
        abort(404)   # also hides other people's bookings
    return render_template("booking_details.html", b=decorate(b),
                           categories={s: catalog.seat_category(s) for s in b["seats"]},
                           cutoff=catalog.CANCEL_CUTOFF_HOURS, gst_percent=catalog.GST_PERCENT)


@bp.route("/bookings/<booking_id>/cancel", methods=["POST"])
@login_required
def cancel(booking_id):
    b = db.get_booking(booking_id)
    if b is None or b["user_email"] != g.user["email"]:
        abort(404)
    if not decorate(b)["can_cancel"]:
        flash(f"This booking can't be cancelled. Cancellation closes "
              f"{catalog.CANCEL_CUTOFF_HOURS} hours before the show.", "error")
    elif db.cancel_booking(booking_id, g.user["email"]):
        flash("Booking cancelled. Your seats have been released.", "success")
    return redirect(url_for("booking.details", booking_id=booking_id))
