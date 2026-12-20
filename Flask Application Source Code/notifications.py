"""Booking confirmation notifications via AWS SNS."""
import logging
import os

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from config import Config

log = logging.getLogger(__name__)


def _get_sns_client():
    """Initialize an AWS SNS client using the configured AWS region."""
    region = os.environ.get("AWS_REGION") or Config.AWS_REGION
    return boto3.client("sns", region_name=region)


def format_booking_subject(booking):
    """Format an SNS booking subject: Movie Name | Date | Show Time | Seats | Booking ID."""
    def _normalize_ws(value):
        return " ".join(str(value).split())

    movie_title = _normalize_ws(booking["movie_title"])
    booking_date = _normalize_ws(booking["date"])
    show_time = _normalize_ws(booking["time_label"])
    seat_list = [_normalize_ws(seat) for seat in booking["seats"]]
    booking_id = _normalize_ws(booking["booking_id"])

    subject = f"{movie_title} | {booking_date} | {show_time} | {', '.join(seat_list)} | {booking_id}"
    if len(subject) <= 100:
        return subject

    compact_subject = f"{movie_title} | {booking_date} | {show_time} | {','.join(seat_list)} | {booking_id}"
    if len(compact_subject) <= 100:
        return compact_subject

    raise ValueError(
        f"SNS subject ({len(compact_subject)} chars) exceeds AWS SNS 100-character limit for booking {booking_id}"
    )


def format_booking_message(booking, user):
    """Format the booking confirmation message using fields from db.py."""
    customer_name = (user or {}).get("name") or "Customer"
    seats = ", ".join(booking["seats"])

    lines = [
        f"Hello {customer_name},",
        "",
        "Thank you for booking with Movie Magic! Your booking is confirmed.",
        "",
        "Booking Details",
        "---------------",
        f"Customer Name  : {customer_name}",
        f"Booking ID     : {booking['booking_id']}",
        f"Movie Title    : {booking['movie_title']}",
        f"Theatre        : {booking['theatre']}",
        f"City           : {booking['city']}",
        f"Booking Date   : {booking['date']}",
        f"Show Time      : {booking['time_label']}",
        f"Selected Seats : {seats}",
        f"Subtotal       : INR {float(booking['subtotal']):,.2f}",
        f"GST            : INR {float(booking['gst']):,.2f}",
        f"Total Amount   : INR {float(booking['total']):,.2f}",
        f"Booking Status : {booking['status']}",
        "",
        "Please keep your Booking ID handy at the theatre.",
        "",
        "Enjoy the show!",
        "Movie Magic",
    ]
    return "\n".join(lines)


def send_booking_confirmation(booking, user):
    """Publish a booking confirmation message to the configured SNS topic.

    Returns True when published successfully, or False if skipped or failed.
    """
    topic_arn = os.environ.get("SNS_TOPIC_ARN", "").strip()
    booking_id = (booking or {}).get("booking_id", "unknown")

    if not topic_arn:
        log.warning(
            "SNS_TOPIC_ARN is not configured; skipping confirmation notification for booking %s",
            booking_id,
        )
        return False

    subject = format_booking_subject(booking)
    message = format_booking_message(booking, user)

    try:
        sns = _get_sns_client()
        response = sns.publish(
            TopicArn=topic_arn,
            Subject=subject,
            Message=message,
        )
        message_id = response.get("MessageId")
        log.info(
            "SNS confirmation published for booking %s (MessageId=%s)",
            booking_id,
            message_id,
        )
        return True
    except ClientError as exc:
        err = exc.response.get("Error", {})
        log.error(
            "SNS publish failed for booking %s: %s - %s",
            booking_id,
            err.get("Code", "ClientError"),
            err.get("Message", "AWS service error"),
        )
        return False
    except (BotoCoreError, Exception) as exc:
        log.error(
            "SNS publish failed for booking %s due to %s",
            booking_id,
            type(exc).__name__,
        )
        return False

