from datetime import date

from flask import Blueprint, Flask, render_template
from flask_wtf.csrf import CSRFError, CSRFProtect

import auth
import booking
import catalog
import movies
from config import Config
from security import LoginLimiter

main = Blueprint("main", __name__)


@main.route("/")
def home():
    return render_template("home.html", featured=catalog.search_movies(status="now"))


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    CSRFProtect(app)
    app.extensions["login_limiter"] = LoginLimiter(
        max_fails=app.config["LOGIN_MAX_FAILS"], max_ip_fails=app.config["LOGIN_MAX_FAILS_PER_IP"],
        window=app.config["LOGIN_WINDOW_SECONDS"])

    app.register_blueprint(auth.bp)
    app.register_blueprint(movies.bp)
    app.register_blueprint(booking.bp)
    app.register_blueprint(main)

    @app.template_filter("inr")
    def inr(value):
        return "₹{:,}".format(int(value))

    @app.template_filter("pretty_date")
    def pretty_date(iso):
        d = date.fromisoformat(iso)
        today = catalog.now_ist().date()
        if d == today:
            return f"Today, {d.day} {d:%b}"
        if (d - today).days == 1:
            return f"Tomorrow, {d.day} {d:%b}"
        return f"{d:%a}, {d.day} {d:%b}"

    app.add_template_filter(catalog.is_upcoming, "is_upcoming")
    app.add_template_filter(catalog.advance_booking_open, "advance_open")
    app.add_template_filter(lambda iso: catalog.booking_opens_on({"release_date": iso}), "opens_on")

    @app.errorhandler(CSRFError)
    def csrf_failed(_):
        return render_template("400.html"), 400

    @app.errorhandler(404)
    def not_found(_):
        return render_template("404.html"), 404

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
