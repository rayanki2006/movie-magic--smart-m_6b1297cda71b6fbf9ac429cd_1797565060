"""Run with:  python -m unittest discover -s tests -v"""
import os
import re
import sys
import tempfile
import time
import unittest
from datetime import timedelta

os.environ["MM_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import catalog  # noqa: E402
import db  # noqa: E402
from app import create_app  # noqa: E402

PASSWORD = "Password1"
TOKEN_RE = re.compile(r'name="csrf-token" content="([^"]+)"')


def post(c, url, data=None):
    """POST with a valid CSRF token, like a browser submitting a form."""
    token = TOKEN_RE.search(c.get("/").get_data(as_text=True)).group(1)
    return c.post(url, data=dict(data or {}, csrf_token=token))


def make_client(email, city="Ballari"):
    c = create_app().test_client()
    post(c, "/register", dict(name="Test User", email=email, city=city, password=PASSWORD, confirm=PASSWORD))
    post(c, "/login", dict(email=email, password=PASSWORD))
    return c


def book(c, show, seats):
    """Reserve seats, then confirm on the checkout page. Returns the ticket URL."""
    r = post(c, f"/book/{show['show_id']}", {"seats": seats})
    assert r.status_code == 302 and "/checkout/" in r.headers["Location"], r.status_code
    r = post(c, r.headers["Location"] + "/confirm")
    return r.headers["Location"]


def a_show(index=0, city="Ballari", theatre=0):
    """An upcoming show for the index-th now-showing movie, so tests don't share seats."""
    movie = catalog.search_movies(city=city)[index]
    for day in reversed(catalog.valid_dates()):
        groups = catalog.shows_by_theatre(movie["id"], city, day)
        if groups:
            return groups[theatre % len(groups)]["shows"][0]
    raise AssertionError("no upcoming shows")


class DataTests(unittest.TestCase):
    def test_all_18_movies_have_posters(self):
        self.assertEqual(len(catalog.MOVIES), 18)
        root = os.path.join(catalog.BASE_DIR, "static")
        for m in catalog.MOVIES:
            self.assertTrue(os.path.exists(os.path.join(root, m["poster"])), m["title"])

    def test_ballari_replaces_kalaburagi(self):
        self.assertIn("Ballari", catalog.CITIES)
        self.assertNotIn("Kalaburagi", catalog.CITIES)
        self.assertTrue(catalog.THEATRES["Ballari"])

    def test_upcoming_split(self):
        soon = {m["title"] for m in catalog.search_movies(status="soon")}
        now = {m["title"] for m in catalog.search_movies(status="now")}
        self.assertIn("Pabbar", now)                    # already released
        self.assertFalse(soon & now)
        self.assertEqual(len(soon) + len(now), 18)
        for m in catalog.MOVIES:                        # coming soon = release date still ahead
            self.assertEqual(catalog.is_upcoming(m), bool(m["release_date"]) and m["release_date"] > catalog.today())


class SeatLayoutTests(unittest.TestCase):
    def test_categories_and_prices(self):
        show = a_show()
        self.assertEqual([catalog.seat_category(s) for s in ("A1", "D1", "H10")], ["Standard", "Premium", "Recliner"])
        self.assertEqual(catalog.seat_price(show, "D1"), show["price"] + 80)
        self.assertEqual(catalog.seat_price(show, "G5"), show["price"] + 180)
        
    def test_seat_page_shows_categories(self):
        c = make_client("layout@test.com")
        body = c.get(f"/book/{a_show(5)['show_id']}").get_data(as_text=True)
        for word in ("Standard", "Premium", "Recliner", "SCREEN"):
            self.assertIn(word, body)


def make_booking_starting_in(email, hours, show_id):
    """Create a booking for a show that starts `hours` from now (for cancel-rule tests)."""
    start = catalog.now_ist() + timedelta(hours=hours)
    show = {"show_id": show_id, "movie_id": "m", "movie_title": "Test Movie", "theatre": "T",
            "city": "Ballari", "date": start.date().isoformat(), "time_label": "1:00 PM",
            "starts_at": start}
    pricing = {"subtotal": 180, "gst": 32, "total": 212}
    hold, _ = db.create_hold(email, show_id, ["A1"], 300)
    return db.confirm_hold(hold["hold_id"], email, show, pricing)


class AdvanceBookingTests(unittest.TestCase):
    def test_upcoming_movie_releasing_this_week_can_be_booked(self):
        c = create_app().test_client()
        found = False
        for m in catalog.search_movies(status="soon"):
            if not catalog.advance_booking_open(m):
                self.assertFalse(any(catalog.shows_by_theatre(m["id"], city, d)
                                     for city in catalog.movie_cities(m) for d in catalog.valid_dates()))
                continue
            found = True
            day = m["release_date"]
            city = catalog.movie_cities(m)[0]
            self.assertTrue(catalog.shows_by_theatre(m["id"], city, day))
            self.assertEqual(catalog.shows_by_theatre(m["id"], city, catalog.valid_dates()[0]), [])
            body = c.get(f"/movies/{m['id']}?city={city}").get_data(as_text=True)   # no date given
            self.assertIn("/book/", body)                       # opens straight on the release date
            self.assertNotIn("Not released yet", body)
            c2 = make_client(f"adv{m['id']}@test.com", city)
            show = catalog.shows_by_theatre(m["id"], city, day)[0]["shows"][0]
            self.assertEqual(c2.get(f"/book/{show['show_id']}").status_code, 200)   # seat layout opens
        if not found:
            self.skipTest("no upcoming movie releases inside the booking window today")

    def test_far_future_movie_not_bookable(self):
        movie = catalog.get_movie("january-12-vidudala")
        self.assertEqual(catalog.advance_booking_open(movie), catalog.is_upcoming(movie) and movie["release_date"] <= catalog.valid_dates()[-1])
        if catalog.is_upcoming(movie) and not catalog.advance_booking_open(movie):   # true until Jan 2027
            body = create_app().test_client().get("/movies/january-12-vidudala").get_data(as_text=True)
            self.assertIn("Booking opens soon", body)
            self.assertNotIn("/book/", body)


class CancelTests(unittest.TestCase):
    def test_cancel_frees_seats(self):
        c = make_client("cancel@test.com")
        show = a_show(6)
        url = book(c, show, ["E2"])
        self.assertIn("Cancel booking", c.get(url).get_data(as_text=True))
        post(c, url + "/cancel")
        self.assertIn("Cancelled", c.get(url).get_data(as_text=True))
        self.assertEqual(db.taken_seats(show["show_id"]), set())
        other = make_client("rebook@test.com")           # the seat can be booked again
        self.assertEqual(post(other, f"/book/{show['show_id']}", {"seats": ["E2"]}).status_code, 302)

    def test_cancel_blocked_close_to_show(self):
        make_client("late@test.com")
        b = make_booking_starting_in("late@test.com", 1, "late_show")
        c = create_app().test_client()
        post(c, "/login", dict(email="late@test.com", password=PASSWORD))
        post(c, f"/bookings/{b['booking_id']}/cancel")
        self.assertEqual(db.get_booking(b["booking_id"])["status"], "CONFIRMED")
        self.assertNotIn("Cancel booking", c.get(f"/bookings/{b['booking_id']}").get_data(as_text=True))

    def test_cannot_cancel_someone_elses_booking(self):
        make_client("victim@test.com")
        b = make_booking_starting_in("victim@test.com", 24, "victim_show")
        attacker = make_client("attacker@test.com")
        self.assertEqual(post(attacker, f"/bookings/{b['booking_id']}/cancel").status_code, 404)
        self.assertEqual(db.get_booking(b["booking_id"])["status"], "CONFIRMED")

    def test_history_search_and_filter(self):
        make_client("hist@test.com")
        up = make_booking_starting_in("hist@test.com", 24, "hist_show_a")
        c = create_app().test_client()
        post(c, "/login", dict(email="hist@test.com", password=PASSWORD))
        self.assertIn(up["booking_id"], c.get("/bookings?status=upcoming").get_data(as_text=True))
        self.assertNotIn(up["booking_id"], c.get("/bookings?status=cancelled").get_data(as_text=True))
        self.assertIn(up["booking_id"], c.get(f"/bookings?q={up['booking_id'][:6].lower()}").get_data(as_text=True))
        self.assertIn("No bookings found", c.get("/bookings?q=ZZZZ").get_data(as_text=True))


class ExtraFeatureTests(unittest.TestCase):
    def test_login_locked_after_5_failures(self):
        make_client("lock@test.com")
        c = create_app().test_client()
        for _ in range(5):
            self.assertEqual(post(c, "/login", dict(email="lock@test.com", password="Wrong123")).status_code, 200)
        self.assertEqual(post(c, "/login", dict(email="lock@test.com", password=PASSWORD)).status_code, 429)

    def test_profile_update(self):
        c = make_client("prof@test.com")
        post(c, "/profile", dict(name="New Name", city="Hyderabad"))
        self.assertEqual(db.get_user("prof@test.com")["city"], "Hyderabad")
        post(c, "/profile", dict(name="X", city="Nowhere"))
        self.assertEqual(db.get_user("prof@test.com")["city"], "Hyderabad")


class SessionTimeoutTests(unittest.TestCase):
    def test_forced_relogin_after_8_hours(self):
        c = make_client("timeout@test.com")
        self.assertEqual(c.get("/bookings").status_code, 200)
        with c.session_transaction() as s:
            s["login_at"] = int(time.time()) - 9 * 3600
        self.assertEqual(c.get("/bookings").status_code, 302)       # session expired

    def test_cookie_lifetime_is_30_minutes(self):
        app = create_app()
        self.assertEqual(app.config["PERMANENT_SESSION_LIFETIME"].total_seconds(), 30 * 60)


class AuthTests(unittest.TestCase):
    def test_csrf_token_required(self):
        c = create_app().test_client()
        self.assertEqual(c.post("/login", data=dict(email="a@b.com", password="x")).status_code, 400)

    def test_register_login_logout(self):
        c = create_app().test_client()
        r = post(c, "/register", dict(name="Ravi Kumar", email="ravi@test.com", city="Ballari",
                                      password=PASSWORD, confirm=PASSWORD))
        self.assertEqual(r.status_code, 302)
        self.assertIsNotNone(db.get_user("ravi@test.com"))
        self.assertNotIn(PASSWORD, str(db.get_user("ravi@test.com")))   # stored hashed
        self.assertEqual(c.get("/bookings").status_code, 302)           # not logged in yet
        post(c, "/login", dict(email="ravi@test.com", password=PASSWORD))
        self.assertEqual(c.get("/bookings").status_code, 200)
        post(c, "/logout")
        self.assertEqual(c.get("/bookings").status_code, 302)

    def test_bad_input_rejected(self):
        c = create_app().test_client()
        for form in (dict(name="", email="x@test.com", city="Ballari"),
                     dict(name="A", email="not-an-email", city="Ballari"),
                     dict(name="A", email="x@test.com", city="Kalaburagi"),
                     dict(name="A", email="x@test.com", city="Ballari", password="short", confirm="short")):
            r = post(c, "/register", dict(form, password=form.get("password", PASSWORD),
                                          confirm=form.get("confirm", PASSWORD)))
            self.assertEqual(r.status_code, 200)
        self.assertIsNone(db.get_user("x@test.com"))

    def test_wrong_password_and_duplicate_email(self):
        make_client("dup@test.com")
        c = create_app().test_client()
        self.assertEqual(post(c, "/login", dict(email="dup@test.com", password="Wrong123")).status_code, 200)
        r = post(c, "/register", dict(name="B", email="dup@test.com", city="Ballari",
                                      password=PASSWORD, confirm=PASSWORD))
        self.assertEqual(r.status_code, 200)

    def test_login_redirect_only_inside_site(self):
        make_client("redir@test.com")
        c = create_app().test_client()
        r = post(c, "/login?next=//evil.com", dict(email="redir@test.com", password=PASSWORD))
        self.assertEqual(r.headers["Location"], "/")


class MovieTests(unittest.TestCase):
    def test_search_pages(self):
        c = create_app().test_client()
        self.assertEqual(c.get("/").status_code, 200)
        body = c.get("/movies?city=Ballari&language=Telugu").get_data(as_text=True)
        self.assertIn("Vrushakarma", body)
        self.assertNotIn("Train", body)                     # Tamil, not in the Telugu filter
        soon = catalog.search_movies(status="soon")
        if soon:
            self.assertIn(soon[0]["title"], c.get("/movies?status=soon").get_data(as_text=True))
        self.assertIn("Pabbar", c.get("/movies?q=pabb&city=").get_data(as_text=True))
        self.assertIn("No movies match", c.get("/movies?q=zzzz").get_data(as_text=True))

    def test_movie_detail_and_showtimes(self):
        c = create_app().test_client()
        show = a_show()
        r = c.get(f"/movies/{show['movie_id']}?city=Ballari&date={show['date']}")
        self.assertIn(show["show_id"], r.get_data(as_text=True))
        self.assertEqual(c.get("/movies/nope").status_code, 404)

    def test_no_shows_before_release_date(self):
        for m in catalog.MOVIES:
            if m["release_date"]:
                for city in catalog.movie_cities(m):
                    for day in catalog.valid_dates():
                        if day < m["release_date"]:
                            self.assertEqual(catalog.shows_by_theatre(m["id"], city, day), [], m["title"])

    def test_hindi_only_where_available(self):
        # Tamil movie is not shown in Ballari
        tamil = catalog.get_movie("train")
        self.assertNotIn("Ballari", catalog.movie_cities(tamil))


class BookingTests(unittest.TestCase):
    def test_login_required(self):
        c = create_app().test_client()
        show = a_show()
        self.assertEqual(c.get(f"/book/{show['show_id']}").status_code, 302)
        self.assertEqual(c.get("/bookings").status_code, 302)

    def test_reserve_then_confirm_and_history(self):
        c = make_client("book@test.com")
        show = a_show(1)
        self.assertEqual(c.get(f"/book/{show['show_id']}").status_code, 200)
        r = post(c, f"/book/{show['show_id']}", {"seats": ["B3", "B4"]})
        self.assertIn("/checkout/", r.headers["Location"])
        review = c.get(r.headers["Location"]).get_data(as_text=True)
        self.assertIn("B3 (Standard)", review)
        self.assertIn("GST (18%)", review)
        self.assertEqual(db.taken_seats(show["show_id"]), set())        # not booked until confirmed
        url = post(c, r.headers["Location"] + "/confirm").headers["Location"]
        self.assertIn("/bookings/MM", url)
        page = c.get(url).get_data(as_text=True)
        pricing = catalog.price_booking(show, ["B3", "B4"])
        self.assertIn(f"\u20b9{pricing['total']:,}", page)
        self.assertIn("MM", c.get("/bookings").get_data(as_text=True))
        self.assertEqual(db.taken_seats(show["show_id"]), {"B3", "B4"})

    def test_ticket_page_title_is_clean(self):
        c = make_client("title@test.com")
        body = c.get(book(c, a_show(3), ["A2"])).get_data(as_text=True)
        title = body[body.index("<title>"):body.index("</title>")]
        self.assertNotIn("<p", title)

    def test_pricing_includes_gst_only(self):
        show = a_show()
        p = catalog.price_booking(show, ["A1", "G5"])
        subtotal = 2 * show["price"] + 180
        self.assertEqual(p["subtotal"], subtotal)
        self.assertNotIn("convenience_fee", p)
        self.assertEqual(p["gst"], (subtotal * 18 + 50) // 100)
        self.assertEqual(p["total"], subtotal + p["gst"])

    def test_hold_expires_after_5_minutes(self):
        c = make_client("expire@test.com")
        show = a_show(7)
        r = post(c, f"/book/{show['show_id']}", {"seats": ["A1"]})
        url = r.headers["Location"]
        self.assertEqual(catalog.HOLD_SECONDS, 300)
        hold_id = url.rsplit("/", 1)[1]
        holds = db._load("holds.json")
        holds[hold_id]["expires_at"] = time.time() - 1                   # pretend 5 minutes passed
        db._save("holds.json", holds)
        self.assertEqual(c.get(url).status_code, 302)                     # review page is gone
        r = post(c, url + "/confirm")
        self.assertEqual(db.taken_seats(show["show_id"]), set())          # not booked
        other = make_client("after-expiry@test.com")
        self.assertEqual(post(other, f"/book/{show['show_id']}", {"seats": ["A1"]}).status_code, 302)

    def test_held_seats_blocked_for_others_and_release_works(self):
        show = a_show(0, theatre=1)
        one, two = make_client("h1@test.com"), make_client("h2@test.com")
        r = post(one, f"/book/{show['show_id']}", {"seats": ["C1"]})
        r2 = post(two, f"/book/{show['show_id']}", {"seats": ["C1"]})
        self.assertEqual(r2.status_code, 200)
        self.assertIn("no longer available", r2.get_data(as_text=True))
        self.assertIn("seat held", two.get(f"/book/{show['show_id']}").get_data(as_text=True))
        post(one, r.headers["Location"] + "/release")
        self.assertEqual(post(two, f"/book/{show['show_id']}", {"seats": ["C1"]}).status_code, 302)

    def test_cannot_confirm_someone_elses_hold(self):
        show = a_show(0, theatre=2)
        one, two = make_client("o1@test.com"), make_client("o2@test.com")
        url = post(one, f"/book/{show['show_id']}", {"seats": ["C2"]}).headers["Location"]
        post(two, url + "/confirm")
        self.assertEqual(db.taken_seats(show["show_id"]), set())

    def test_double_booking_blocked(self):
        show = a_show(2)
        one, two = make_client("one@test.com"), make_client("two@test.com")
        book(one, show, ["C5"])
        r = post(two, f"/book/{show['show_id']}", {"seats": ["C5", "C6"]})
        self.assertEqual(r.status_code, 200)
        self.assertIn("no longer available", r.get_data(as_text=True))
        self.assertNotIn("C6", db.held_seats(show["show_id"]))

    def test_seat_validation(self):
        c = make_client("seats@test.com")
        show = a_show(3)
        for seats in ([], ["Z9"], ["A11"], ["A1", "A2", "A3", "A4", "A5", "A6", "A7"]):
            r = post(c, f"/book/{show['show_id']}", {"seats": seats})
            self.assertEqual(r.status_code, 200)
        self.assertEqual(db.taken_seats(show["show_id"]), set())

    def test_bad_show_and_other_users_booking(self):
        c = make_client("owner@test.com")
        self.assertEqual(c.get("/book/fake_show_2020-01-01_1000").status_code, 302)
        show = a_show(4)
        url = book(c, show, ["D1"])
        other = make_client("other@test.com")
        self.assertEqual(other.get(url).status_code, 404)


if __name__ == "__main__":
    unittest.main()
