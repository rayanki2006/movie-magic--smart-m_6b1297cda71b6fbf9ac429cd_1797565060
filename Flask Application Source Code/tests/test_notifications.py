"""Unit tests for Milestone 3 SNS booking confirmation notifications.

Run with:  python -m unittest tests/test_notifications.py -v
"""
import os
import re
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from botocore.exceptions import BotoCoreError, ClientError

os.environ["MM_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import catalog  # noqa: E402
import db  # noqa: E402
import notifications  # noqa: E402
from app import create_app  # noqa: E402

TOKEN_RE = re.compile(r'name="csrf-token" content="([^"]+)"')


def _sample_user():
    return {
        "email": "ananya@example.com",
        "name": "Ananya Rao",
        "city": "Ballari",
        "password_hash": "hashed",
        "created_at": "2026-12-19T10:00:00+00:00",
    }


def _sample_booking():
    return {
        "booking_id": "MM1A2B3C4D",
        "user_email": "ananya@example.com",
        "show_id": "pabbar_Ballari_0_2026-12-19_1800",
        "movie_id": "pabbar",
        "movie_title": "Pabbar",
        "theatre": "Radhika Theatre",
        "city": "Ballari",
        "date": "2026-12-19",
        "time_label": "6:00 PM",
        "starts_at": "2026-12-19T18:00:00+05:30",
        "seats": ["B3", "B4"],
        "subtotal": 360.0,
        "gst": 65.0,
        "total": 425.0,
        "status": "CONFIRMED",
        "created_at": "2026-12-19T10:05:00+00:00",
        "cancelled_at": None,
    }


class NotificationClientAndFormattingTests(unittest.TestCase):
    def test_get_sns_client_uses_configured_region(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AWS_REGION", None)
            with patch("notifications.boto3.client") as mock_client:
                notifications._get_sns_client()
                mock_client.assert_called_once_with("sns", region_name="ap-southeast-2")

    def test_format_booking_message_includes_all_required_fields(self):
        booking = _sample_booking()
        user = _sample_user()

        msg = notifications.format_booking_message(booking, user)

        expected_fragments = [
            "Ananya Rao",
            "MM1A2B3C4D",
            "Pabbar",
            "Radhika Theatre",
            "Ballari",
            "2026-12-19",
            "6:00 PM",
            "B3, B4",
            "360.00",
            "65.00",
            "425.00",
            "CONFIRMED",
        ]
        for fragment in expected_fragments:
            self.assertIn(fragment, msg)

        subject = notifications.format_booking_subject(booking)
        self.assertIn("MM1A2B3C4D", subject)
        self.assertLessEqual(len(subject), 100)


class NotificationPublishTests(unittest.TestCase):
    def test_missing_sns_topic_arn_returns_false_without_publishing(self):
        with patch.dict(os.environ, {"SNS_TOPIC_ARN": ""}, clear=False):
            with patch("notifications.boto3.client") as mock_client:
                with self.assertLogs("notifications", level="WARNING") as cm:
                    result = notifications.send_booking_confirmation(
                        _sample_booking(), _sample_user()
                    )

        self.assertFalse(result)
        mock_client.assert_not_called()
        self.assertTrue(any("SNS_TOPIC_ARN" in entry for entry in cm.output))

    def test_publish_success_logs_message_id_and_returns_true(self):
        mock_sns = MagicMock()
        mock_sns.publish.return_value = {"MessageId": "msg-12345"}
        arn = "arn:aws:sns:ap-southeast-2:123456789012:MovieMagicBookingNotifications"

        with patch.dict(
            os.environ,
            {"SNS_TOPIC_ARN": arn, "AWS_REGION": "ap-southeast-2"},
            clear=False,
        ):
            with patch("notifications.boto3.client", return_value=mock_sns) as mock_client:
                with self.assertLogs("notifications", level="INFO") as cm:
                    result = notifications.send_booking_confirmation(
                        _sample_booking(), _sample_user()
                    )

        self.assertTrue(result)
        mock_client.assert_called_once_with("sns", region_name="ap-southeast-2")
        mock_sns.publish.assert_called_once()
        kwargs = mock_sns.publish.call_args.kwargs
        self.assertEqual(kwargs["TopicArn"], arn)
        self.assertIn("MM1A2B3C4D", kwargs["Subject"])
        self.assertIn("Pabbar", kwargs["Message"])
        self.assertTrue(any("msg-12345" in entry for entry in cm.output))

    def test_client_error_returns_false_without_leaking_credentials(self):
        mock_sns = MagicMock()
        mock_sns.publish.side_effect = ClientError(
            {"Error": {"Code": "AuthorizationError", "Message": "Not authorized"}},
            "Publish",
        )
        arn = "arn:aws:sns:ap-southeast-2:123456789012:MovieMagicBookingNotifications"

        with patch.dict(
            os.environ,
            {
                "SNS_TOPIC_ARN": arn,
                "AWS_ACCESS_KEY_ID": "AKIAFAKEKEY123456789",
                "AWS_SECRET_ACCESS_KEY": "super-secret-value-xyz",
            },
            clear=False,
        ):
            with patch("notifications.boto3.client", return_value=mock_sns):
                with self.assertLogs("notifications", level="ERROR") as cm:
                    result = notifications.send_booking_confirmation(
                        _sample_booking(), _sample_user()
                    )

        self.assertFalse(result)
        joined = "\n".join(cm.output)
        self.assertIn("AuthorizationError", joined)
        self.assertNotIn("AKIAFAKEKEY123456789", joined)
        self.assertNotIn("super-secret-value-xyz", joined)

    def test_botocore_error_returns_false_without_leaking_message(self):
        mock_sns = MagicMock()
        mock_sns.publish.side_effect = BotoCoreError()
        arn = "arn:aws:sns:ap-southeast-2:123456789012:MovieMagicBookingNotifications"

        with patch.dict(os.environ, {"SNS_TOPIC_ARN": arn}, clear=False):
            with patch("notifications.boto3.client", return_value=mock_sns):
                with self.assertLogs("notifications", level="ERROR") as cm:
                    result = notifications.send_booking_confirmation(
                        _sample_booking(), _sample_user()
                    )

        self.assertFalse(result)
        self.assertTrue(any("BotoCoreError" in entry for entry in cm.output))


class BookingConfirmationIntegrationTests(unittest.TestCase):
    def test_sns_failure_does_not_undo_confirmed_booking(self):
        client = create_app().test_client()
        token = TOKEN_RE.search(client.get("/").get_data(as_text=True)).group(1)
        client.post(
            "/register",
            data={
                "name": "SNS Failure Tester",
                "email": "snsfail@test.com",
                "city": "Ballari",
                "password": "Password1",
                "confirm": "Password1",
                "csrf_token": token,
            },
        )
        token = TOKEN_RE.search(client.get("/").get_data(as_text=True)).group(1)
        client.post(
            "/login",
            data={
                "email": "snsfail@test.com",
                "password": "Password1",
                "csrf_token": token,
            },
        )

        movie = catalog.search_movies(city="Ballari")[0]
        show = None
        for day in catalog.valid_dates():
            groups = catalog.shows_by_theatre(movie["id"], "Ballari", day)
            if groups:
                show = groups[0]["shows"][0]
                break
        self.assertIsNotNone(show)

        token = TOKEN_RE.search(client.get("/").get_data(as_text=True)).group(1)
        res = client.post(
            f"/book/{show['show_id']}",
            data={"seats": ["A5"], "csrf_token": token},
        )
        self.assertEqual(res.status_code, 302)
        checkout_url = res.headers["Location"]

        token = TOKEN_RE.search(client.get(checkout_url).get_data(as_text=True)).group(1)
        with patch(
            "booking.notifications.send_booking_confirmation",
            side_effect=RuntimeError("Simulated SNS failure"),
        ) as mock_notify:
            confirm_res = client.post(
                checkout_url + "/confirm",
                data={"csrf_token": token},
            )

        self.assertEqual(confirm_res.status_code, 302)
        self.assertIn("/bookings/MM", confirm_res.headers["Location"])
        mock_notify.assert_called_once()

        booking_id = confirm_res.headers["Location"].rsplit("/", 1)[1]
        saved = db.get_booking(booking_id)
        self.assertIsNotNone(saved)
        self.assertEqual(saved["status"], "CONFIRMED")
        self.assertIn("A5", db.taken_seats(show["show_id"]))


if __name__ == "__main__":
    unittest.main()
