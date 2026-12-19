import math
import re
import time
from functools import wraps

from flask import (Blueprint, current_app, flash, g, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import catalog
import db

bp = Blueprint("auth", __name__)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Log in to continue.", "error")
            nxt = request.full_path.rstrip("?") if request.method == "GET" else None
            return redirect(url_for("auth.login", next=nxt))
        return view(*args, **kwargs)
    return wrapped


@bp.before_app_request
def load_logged_in_user():
    g.user = None
    email = session.get("email")
    if not email:
        return
    # The cookie itself expires after 30 idle minutes (config). This also forces a
    # fresh login after 8 hours, however active the user is.
    limit = current_app.config["ABSOLUTE_SESSION_HOURS"] * 3600
    if time.time() - session.get("login_at", 0) > limit:
        session.clear()
        flash("Your session expired. Please log in again.", "error")
        return
    g.user = db.get_user(email)
    if g.user is None:   # the account no longer exists
        session.clear()


def password_error(password, min_len):
    if (len(password) < min_len or not re.search(r"[a-z]", password)
            or not re.search(r"[A-Z]", password) or not re.search(r"\d", password)):
        return (f"Password needs at least {min_len} characters, including an uppercase "
                "letter, a lowercase letter and a number.")
    return None


def _safe_next(target):
    """Only allow links inside this site."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return None


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("main.home"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        city = request.form.get("city", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if not name:
            error = "Enter your full name."
        elif not EMAIL_RE.match(email):
            error = "Enter a valid email address."
        elif city not in catalog.CITIES:
            error = "Choose your city from the list."
        else:
            error = password_error(password, current_app.config["MIN_PASSWORD_LENGTH"])
            if error is None and password != confirm:
                error = "The two passwords don't match."

        if error is None:
            if db.create_user(name, email, generate_password_hash(password), city) is None:
                error = "An account with this email already exists. Log in instead."
            else:
                flash("Account created. Log in to book your first show.", "success")
                return redirect(url_for("auth.login"))
        flash(error, "error")
    return render_template("register.html", form=request.form, cities=catalog.CITIES)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("main.home"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        limiter = current_app.extensions["login_limiter"]
        ip = request.remote_addr or "unknown"
        wait = limiter.blocked_for(email, ip)
        if wait:
            flash(f"Too many failed attempts. Try again in {math.ceil(wait / 60)} minute(s).", "error")
            return render_template("login.html", form=request.form), 429
        user = db.get_user(email) if email else None
        if user is None or not check_password_hash(user["password_hash"], password):
            limiter.record_failure(email, ip)
            flash("Email or password is incorrect.", "error")
        else:
            limiter.reset(email)
            session.clear()
            session["email"] = user["email"]
            session["login_at"] = int(time.time())
            session.permanent = True
            flash(f"Welcome back, {user['name'].split()[0]}.", "success")
            return redirect(_safe_next(request.args.get("next")) or url_for("main.home"))
    return render_template("login.html", form=request.form)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You're logged out.", "success")
    return redirect(url_for("main.home"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        city = request.form.get("city", "").strip()
        if not name:
            flash("Enter your full name.", "error")
        elif city not in catalog.CITIES:
            flash("Choose your city from the list.", "error")
        else:
            db.update_user(g.user["email"], name, city)
            flash("Profile updated.", "success")
            return redirect(url_for("auth.profile"))
    return render_template("profile.html", form=request.form, cities=catalog.CITIES)
