from flask import Blueprint, abort, g, render_template, request

import catalog

bp = Blueprint("movies", __name__)


def _default_city():
    """The logged-in user's city."""
    return g.user["city"] if g.user and g.user["city"] in catalog.CITIES else ""


@bp.route("/movies")
def list_movies():
    a = request.args
    q = a.get("q", "").strip()
    city = a["city"] if "city" in a else _default_city()
    city = city if city in catalog.CITIES else ""
    language = a.get("language", "")
    language = language if language in catalog.languages() else ""
    status = "soon" if a.get("status") == "soon" else "now"

    movies = catalog.search_movies(q, city, language, status)
    counts = {s: len(catalog.search_movies(q, city, language, s)) for s in ("now", "soon")}
    return render_template("movies.html", movies=movies, counts=counts, q=q, city=city,
                           language=language, status=status, cities=catalog.CITIES,
                           languages=catalog.languages())


@bp.route("/movies/<movie_id>")
def movie_detail(movie_id):
    movie = catalog.get_movie(movie_id)
    if movie is None:
        abort(404)
    cities = catalog.movie_cities(movie)
    city = request.args.get("city") or _default_city()
    if city not in cities:
        city = cities[0]
    dates = catalog.booking_dates(movie)    # an upcoming movie starts on its release date
    day = request.args.get("date")
    if day not in dates:
        day = dates[0] if dates else ""
    return render_template("movie_detail.html", movie=movie, city=city, cities=cities,
                           day=day, dates=dates, upcoming=catalog.is_upcoming(movie),
                           theatres=catalog.shows_by_theatre(movie_id, city, day) if day else [])
