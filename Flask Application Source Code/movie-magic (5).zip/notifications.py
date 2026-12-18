"""Booking confirmation. Milestone 3 replaces this with boto3 `sns.publish(...)`."""
import logging

log = logging.getLogger(__name__)


def send_booking_confirmation(booking, user):
    log.info("Booking %s confirmed for %s (SNS email is added in Milestone 3)",
             booking["booking_id"], user["email"])
