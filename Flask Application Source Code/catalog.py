"""Movies, cities, theatres, showtimes and seat layout.

Movies are read from movies.json. Showtimes are generated for the next few days,
so the schedule never goes stale. In Milestone 2 the movies can move into the
DynamoDB `Movies` table; the function names here can stay the same.
"""
import boto3
from config import Config
import json
import os
import re
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SHOW_DAYS = 7          # how many days ahead you can book (upcoming movies releasing in this window can be pre-booked)
HOLD_SECONDS = 300       # reserved seats must be confirmed within 5 minutes
GST_PERCENT = 18         # on the ticket price
CANCEL_CUTOFF_HOURS = 2   # a booking can be cancelled until this long before the show
MAX_SEATS = 6          # seats per booking
ROWS = "ABCDEFGH"
COLS = 10
AISLE_AFTER = 5        # walkway between seat 5 and seat 6
# (category, rows, extra rupees added to the theatre's base price)
CATEGORIES = [("Standard", "ABC", 0), ("Premium", "DEF", 80), ("Recliner", "GH", 180)]
_ROW_CATEGORY = {r: (name, extra) for name, rows, extra in CATEGORIES for r in rows}
TIMES = ["10:30", "13:45", "16:30", "19:15", "22:00"]

CITIES = ["Ballari", "Bengaluru", "Hyderabad", "Mumbai", "Chennai"]
CITY_LANGUAGES = {
    "Ballari":   {"Kannada", "Telugu", "Hindi", "English"},
    "Bengaluru": {"Kannada", "Telugu", "Tamil", "Malayalam", "Hindi", "English"},
    "Hyderabad": {"Telugu", "Hindi", "English", "Tamil"},
    "Mumbai":    {"Hindi", "English", "Telugu"},
    "Chennai":   {"Tamil", "Telugu", "Malayalam", "English", "Hindi"},
}
LANGUAGE_ORDER = ["Telugu", "Tamil", "Kannada", "Malayalam", "Hindi", "English"]

# price = base rupees per ticket (Standard seat); Premium and Recliner cost extra
THEATRES = {
    "Ballari":   [dict(id="bly1", name="Movietime Cinemas, SLN Mall", price=180),
                  dict(id="bly2", name="R R Multiplex", price=150),
                  dict(id="bly3", name="Vishal Theatre", price=120)],
    "Bengaluru": [dict(id="blr1", name="Orion Screens", price=250),
                  dict(id="blr2", name="Lalbagh Picture House", price=200)],
    "Hyderabad": [dict(id="hyd1", name="Charminar Multiplex", price=220),
                  dict(id="hyd2", name="Hitech Cinemas", price=260)],
    "Mumbai":    [dict(id="mum1", name="Marine Drive Talkies", price=300),
                  dict(id="mum2", name="Bandra Grand", price=280)],
    "Chennai":   [dict(id="che1", name="Marina Cinemas", price=200),
                  dict(id="che2", name="T Nagar Screens", price=180)],
}

_SEAT_RE = re.compile(r"^[A-H](?:[1-9]|10)$")


def now_ist():
    return datetime.now(IST).replace(tzinfo=None)


def today():
    return now_ist().date().isoformat()


# ---------- movies ----------
def _load_movies():
    # Read from DynamoDB
    if Config.MM_STORAGE == "dynamodb":
        dynamodb = boto3.resource(
            "dynamodb",
            region_name=Config.AWS_REGION
        )

        table = dynamodb.Table(Config.MOVIES_TABLE)

        movies = []
        response = table.scan()

        movies.extend(response.get("Items", []))

        while "LastEvaluatedKey" in response:
            response = table.scan(
                ExclusiveStartKey=response["LastEvaluatedKey"]
            )
            movies.extend(response.get("Items", []))

        # Convert DynamoDB key "Movies" into application field "id"
        for movie in movies:
            movie["id"] = movie.pop("Movies")

        return movies

    # Read from local JSON
    with open(os.path.join(BASE_DIR, "movies.json"), encoding="utf-8") as f:
        return json.load(f)


MOVIES = _load_movies()


def get_movie(movie_id):
    return next((m for m in MOVIES if m["id"] == movie_id), None)


def is_upcoming(movie):
    """True while the release date is still in the future."""
    return bool(movie["release_date"]) and movie["release_date"] > today()


def advance_booking_open(movie):
    """An upcoming movie whose release date falls inside the booking window."""
    return is_upcoming(movie) and movie["release_date"] <= valid_dates()[-1]


def booking_dates(movie):
    """Dates this movie can be booked on (from its release date onwards)."""
    return [d for d in valid_dates() if not movie["release_date"] or d >= movie["release_date"]]


def booking_opens_on(movie):
    """The first day the movie's release date falls inside the booking window."""
    d = datetime.strptime(movie["release_date"], "%Y-%m-%d") - timedelta(days=SHOW_DAYS - 1)
    return d.date().isoformat()


def languages():
    present = {m["language"] for m in MOVIES}
    return [l for l in LANGUAGE_ORDER if l in present]


def movie_cities(movie):
    return [c for c in CITIES if movie["language"] in CITY_LANGUAGES[c]]


def search_movies(q="", city="", language="", status="now"):
    """status: 'now' (in theatres) or 'soon' (upcoming)."""
    q = q.lower()
    result = []
    for m in MOVIES:
        if (status == "soon") != is_upcoming(m):
            continue
        if q and q not in m["title"].lower():
            continue
        if city and city not in movie_cities(m):
            continue
        if language and m["language"] != language:
            continue
        result.append(m)
    return result


# ---------- shows ----------
def valid_dates():
    start = now_ist().date()
    return [(start + timedelta(days=i)).isoformat() for i in range(SHOW_DAYS)]


def _build_show(movie, city, theatre, day, hhmm):
    starts_at = datetime.strptime(f"{day} {hhmm}", "%Y-%m-%d %H:%M")
    return {
        "show_id": f"{movie['id']}_{theatre['id']}_{day}_{hhmm.replace(':', '')}",
        "movie_id": movie["id"], "movie_title": movie["title"],
        "city": city, "theatre": theatre["name"], "date": day,
        "time_label": starts_at.strftime("%I:%M %p").lstrip("0"),
        "price": theatre["price"], "starts_at": starts_at,
    }


def shows_by_theatre(movie_id, city, day):
    """Upcoming shows for one movie, city and date, grouped by theatre."""
    movie = get_movie(movie_id)
    if (not movie or city not in movie_cities(movie) or day not in valid_dates()
            or (movie["release_date"] and movie["release_date"] > day)):
        return []
    now, result = now_ist(), []
    for idx, theatre in enumerate(THEATRES[city]):
        first = (MOVIES.index(movie) + idx) % 3
        shows = [_build_show(movie, city, theatre, day, t) for t in TIMES[first:first + 3]]
        shows = [s for s in shows if s["starts_at"] > now]
        if shows:
            result.append({"theatre": theatre, "shows": shows})
    return result


def get_show(show_id):
    """Return a show only if it really exists and has not started yet."""
    parts = show_id.split("_")
    if len(parts) != 4:
        return None
    movie_id, _theatre, day, _hhmm = parts
    for city in CITIES:
        for entry in shows_by_theatre(movie_id, city, day):
            for show in entry["shows"]:
                if show["show_id"] == show_id:
                    return show
    return None


# ---------- seats ----------
def valid_seat(seat_id):
    return bool(_SEAT_RE.match(seat_id))


def seat_sort_key(seat_id):
    return (seat_id[0], int(seat_id[1:]))


def seat_category(seat_id):
    return _ROW_CATEGORY[seat_id[0]][0]


def seat_price(show, seat_id):
    return show["price"] + _ROW_CATEGORY[seat_id[0]][1]


def seat_rows(show):
    rows = []
    for r in ROWS:
        name = _ROW_CATEGORY[r][0]
        rows.append({"letter": r, "category": name, "cls": name.lower(),
                     "price": seat_price(show, f"{r}1"),
                     "seats": [{"id": f"{r}{n}", "number": n} for n in range(1, COLS + 1)]})
    return rows


def legend(show):
    return [{"name": name, "cls": name.lower(), "price": seat_price(show, f"{rows[0]}1")}
            for name, rows, _extra in CATEGORIES]


def price_booking(show, seats):
    subtotal = sum(seat_price(show, s) for s in seats)
    gst = (subtotal * GST_PERCENT + 50) // 100
    return {"subtotal": subtotal, "gst": gst, "total": subtotal + gst}
