
import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


class Config:
    # Flask settings
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")
    SESSION_COOKIE_NAME = "mm_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)
    ABSOLUTE_SESSION_HOURS = 8
    MIN_PASSWORD_LENGTH = 8
    LOGIN_MAX_FAILS = 5
    LOGIN_MAX_FAILS_PER_IP = 20
    LOGIN_WINDOW_SECONDS = 15 * 60

    # AWS DynamoDB settings
    AWS_REGION = os.environ.get("AWS_REGION", "ap-southeast-2")

    USERS_TABLE = "Users"
    MOVIES_TABLE = "Movies"
    BOOKINGS_TABLE = "Bookings"
    SEATLOCKS_TABLE = "SeatLocks"

    # AWS SNS settings
    SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")

    # Keep JSON storage until DynamoDB integration is tested
    MM_STORAGE = os.environ.get("MM_STORAGE", "local").lower()
