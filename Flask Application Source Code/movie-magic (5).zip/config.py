import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")
    SESSION_COOKIE_NAME = "mm_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)   # idle timeout (renewed on each request)
    ABSOLUTE_SESSION_HOURS = 8                            # forced re-login after this long
    MIN_PASSWORD_LENGTH = 8
    LOGIN_MAX_FAILS = 5              # failed logins per email ...
    LOGIN_MAX_FAILS_PER_IP = 20
    LOGIN_WINDOW_SECONDS = 15 * 60   # ... within 15 minutes
