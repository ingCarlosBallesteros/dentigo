"""La reserva exige verificar el correo, sin tráfico real en las pruebas."""
from datetime import timedelta
import json
import unittest
from unittest.mock import MagicMock, patch

from app import create_app
from extensions import db
from privacy import open_text, seal
import booking_verification as v


class BookingVerificationTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "BOOKING_VERIFICATION_MODE": "simulation"})
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.owner = "web:11111111111111111111111111111111"
        self.binding = {"name": "Paciente de prueba", "service": 1, "professional": 18, "start": "2027-01-05T10:00"}
        self.email, self.phone = "prueba@example.org", "+573001112233"

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.context.pop()

    def start(self, owner=None, binding=None):
        status = v.start_challenge(owner or self.owner, binding or self.binding, self.email, self.phone)
        db.session.commit()
        return status

    def live(self):
        self.app.config.update(BOOKING_VERIFICATION_MODE="live", BOOKING_SMTP_HOST="smtp.example.org",
            BOOKING_SMTP_USERNAME="mailer", BOOKING_SMTP_PASSWORD="test-smtp-secret", BOOKING_SMTP_FROM="citas@example.org")

    def accepted(self, challenge_id):
        deliveries = v.BookingDelivery.query.filter_by(challenge_id=challenge_id).all()
        codes = {row.channel: open_text(row.code_cipher) for row in deliveries}
        with patch.object(v, "_send_email", return_value=("accepted", None, None)), patch.object(v, "_send_whatsapp", return_value=("accepted", None, "wamid.test")):
            v.work_once()
        return codes

    def test_live_is_default_and_missing_delivery_fails_closed(self):
        self.app.config.pop("BOOKING_VERIFICATION_MODE")
        with self.assertRaises(v.VerificationError) as error:
            self.start()
        self.assertEqual(error.exception.code, "delivery_unavailable")
        self.assertEqual(v.BookingChallenge.query.count(), 0)

    def test_simulation_cannot_be_enabled_in_production(self):
        self.app.testing = False
        with self.assertRaises(v.VerificationError) as error:
            self.start()
        self.assertEqual(error.exception.code, "unsafe_mode")

    def test_email_required_and_consumption_single_use(self):
        status = self.start()
        self.assertNotIn("whatsapp", status)
        with self.assertRaises(v.VerificationError) as error:
            v.consume_verified(self.owner, status["id"], self.binding)
        self.assertEqual(error.exception.code, "not_verified")
        verified = v.verify_channel(self.owner, status["id"], "email", "123456")
        self.assertEqual(verified["status"], "verified")
        v.consume_verified(self.owner, status["id"], self.binding)
        db.session.commit()
        with self.assertRaises(v.VerificationError) as error:
            v.consume_verified(self.owner, status["id"], self.binding)
        self.assertEqual(error.exception.code, "consumed")

    def test_owner_and_exact_intent_prevent_reuse(self):
        status = self.start()
        with self.assertRaises(v.VerificationError):
            v.verify_channel("another-session", status["id"], "email", "123456")
        for channel in v.CHANNELS:
            v.verify_channel(self.owner, status["id"], channel, status[channel]["simulation_code"])
        changed = {**self.binding, "professional": 19}
        with self.assertRaises(v.VerificationError) as error:
            v.consume_verified(self.owner, status["id"], changed)
        self.assertEqual(error.exception.code, "intent_changed")
        self.assertIsNone(db.session.get(v.BookingChallenge, status["id"]).consumed_at)

    def test_wrong_channel_and_0000_count_towards_lockout(self):
        status = self.start()
        for attempt, code in enumerate(("0000", "654321", "１２３４５６", "12345", "999999"), 1):
            result = v.verify_channel(self.owner, status["id"], "email", code)
            db.session.commit()
            self.assertEqual(db.session.get(v.BookingCode, (status["id"], "email")).attempts, attempt)
            self.assertIn(result["error"], {"incorrect_code", "locked"})
        self.assertEqual(v.verify_channel(self.owner, status["id"], "email", "123456")["error"], "locked")
        self.assertFalse(v.challenge_status(self.owner, status["id"])["email"]["verified"])

    def test_expiry_enforced_even_when_email_previously_verified(self):
        status = self.start()
        for channel in v.CHANNELS:
            v.verify_channel(self.owner, status["id"], channel, status[channel]["simulation_code"])
        db.session.get(v.BookingChallenge, status["id"]).expires_at = v.utcnow() - timedelta(seconds=1)
        db.session.commit()
        with self.assertRaises(v.VerificationError) as error:
            v.consume_verified(self.owner, status["id"], self.binding)
        self.assertEqual(error.exception.code, "expired")

    def test_live_codes_are_random_encrypted_and_not_in_public_status(self):
        self.live()
        with patch.object(v.secrets, "randbelow", return_value=135790):
            status = self.start()
        self.assertEqual(status["email"]["status"], "queued")
        self.assertNotIn("simulation_code", status["email"])
        self.assertNotIn("135790", json.dumps(status))
        rows = v.BookingDelivery.query.all()
        self.assertEqual({open_text(row.code_cipher) for row in rows}, {"135790"})
        self.assertTrue(all(row.code_cipher not in {"135790"} for row in rows))
        self.assertTrue(all(len(row.code_hash) == 64 for row in v.BookingCode.query.all()))

    def test_smtp_alone_is_ready_and_only_email_is_enqueued(self):
        self.live()
        # No WhatsApp setting or token is needed; even stale values are ignored.
        self.app.config.update(WA_ENABLED="1", WA_ACCESS_TOKEN="expired-token")
        self.assertEqual(v.configuration_status(),
                         {"ready": True, "simulation": False, "email": True, "whatsapp": False})
        self.start()
        self.assertEqual([row.channel for row in v.BookingCode.query.all()], ["email"])
        self.assertEqual([row.channel for row in v.BookingDelivery.query.all()], ["email"])
        with patch.object(v, "_send_email", return_value=("accepted", None, None)) as email_sender, \
             patch.object(v, "_send_whatsapp") as whatsapp_sender:
            v.work_once()
        email_sender.assert_called_once()
        whatsapp_sender.assert_not_called()

    def test_queue_waits_for_provider_and_ambiguous_send_does_not_claim_delivery(self):
        self.live()
        status = self.start()
        codes = {r.channel: open_text(r.code_cipher) for r in v.BookingDelivery.query.all()}
        self.assertEqual(v.verify_channel(self.owner, status["id"], "email", codes["email"])["error"], "not_sent")
        db.session.commit()
        with patch.object(v, "_send_email", side_effect=smtplib_error()), patch.object(v, "_send_whatsapp", return_value=("failed", "provider_rejected", None)):
            v.work_once()
        after = v.challenge_status(self.owner, status["id"])
        self.assertEqual(after["email"]["status"], "uncertain")
        self.assertNotIn("whatsapp", after)
        self.assertTrue(all(not row.code_cipher for row in v.BookingDelivery.query.all()))

    def test_resend_rotates_only_requested_code_after_cooldown(self):
        self.live()
        with patch.object(v.secrets, "randbelow", return_value=111111):
            status = self.start()
        old = self.accepted(status["id"])
        with self.assertRaises(v.VerificationError) as error:
            v.resend_channel(self.owner, status["id"], "email")
        self.assertEqual(error.exception.code, "cooldown")
        row = db.session.get(v.BookingCode, (status["id"], "email"))
        row.sent_at -= timedelta(seconds=61)
        db.session.commit()
        with patch.object(v.secrets, "randbelow", return_value=333333):
            v.resend_channel(self.owner, status["id"], "email")
        db.session.commit()
        with patch.object(v, "_send_email", return_value=("accepted", None, None)):
            v.work_once()
        self.assertEqual(v.verify_channel(self.owner, status["id"], "email", old["email"])["error"], "incorrect_code")
        self.assertEqual(v.verify_channel(self.owner, status["id"], "email", "333333")["status"], "verified")

    def test_repeated_start_is_idempotent_without_extra_rate_charge(self):
        self.live()
        status = self.start()
        for _ in range(8):
            self.assertEqual(self.start()["id"], status["id"])
        self.assertEqual(v.BookingDelivery.query.count(), 1)
        self.assertTrue(all(row.count == 1 for row in v.BookingRate.query.all()))

    def test_start_renews_email_when_original_nearly_expired(self):
        status = self.start()
        db.session.get(v.BookingChallenge, status["id"]).expires_at = v.utcnow() + timedelta(seconds=40)
        db.session.commit()
        replacement = self.start()
        self.assertNotEqual(status["id"], replacement["id"])
        self.assertEqual(v.challenge_status(self.owner, status["id"])["status"], "expired")
        self.assertFalse(replacement["email"]["verified"])
        self.assertNotIn("whatsapp", replacement)

    def test_delivery_ack_does_not_overwrite_concurrent_resend_generation(self):
        self.live()
        status = self.start()
        code = db.session.get(v.BookingCode, (status["id"], "email"))
        code.sent_at -= timedelta(seconds=61)
        db.session.commit()

        def rotate_while_sending(_destination, _code):
            v.resend_channel(self.owner, status["id"], "email")
            db.session.commit()
            return "accepted", None, None

        with patch.object(v, "_send_email", side_effect=rotate_while_sending):
            self.assertTrue(v.deliver_one())
        latest = db.session.get(v.BookingCode, (status["id"], "email"))
        self.assertEqual(latest.generation, 2)
        self.assertEqual(latest.delivery_status, "queued")
        self.assertEqual(v.BookingDelivery.query.filter_by(channel="email", generation=2, status="queued").count(), 1)

    def test_superseded_and_expired_codes_are_not_sent(self):
        self.live()
        status = self.start()
        self.start(binding={**self.binding, "professional": 19})
        with patch.object(v, "_send_email", return_value=("accepted", None, None)) as email_sender, patch.object(v, "_send_whatsapp", return_value=("accepted", None, "id")) as wa_sender:
            v.work_once()
        self.assertEqual(email_sender.call_count, 1)
        wa_sender.assert_not_called()
        self.assertTrue(all(row.status == "cancelled" for row in v.BookingDelivery.query.filter_by(challenge_id=status["id"])))

    def test_recipient_rate_limit_survives_distinct_sessions(self):
        for i in range(5):
            self.start(owner=f"session-{i}")
        with self.assertRaises(v.VerificationError) as error:
            self.start(owner="session-6")
        self.assertEqual(error.exception.code, "rate_limited")

    def test_contact_or_slot_change_invalidates_previous_challenge(self):
        status = self.start()
        second = self.start(binding={**self.binding, "start": "2027-01-05T11:00"})
        self.assertNotEqual(status["id"], second["id"])
        with self.assertRaises(v.VerificationError) as error:
            v.verify_channel(self.owner, status["id"], "email", "123456")
        self.assertEqual(error.exception.code, "expired")

    def test_consume_rolls_back_with_failed_booking_transaction(self):
        status = self.start()
        for channel in v.CHANNELS:
            v.verify_channel(self.owner, status["id"], channel, status[channel]["simulation_code"])
        db.session.commit()
        with db.session.begin_nested():
            v.consume_verified(self.owner, status["id"], self.binding)
            db.session.rollback()
        self.assertIsNone(db.session.get(v.BookingChallenge, status["id"]).consumed_at)

    def test_whatsapp_can_neither_send_nor_verify_nor_resend(self):
        self.live()
        status = self.start()
        with patch("requests.post") as sender:
            self.assertEqual(v._send_whatsapp(self.phone, "123456"), ("failed", "channel_disabled", None))
        sender.assert_not_called()
        for operation in (
            lambda: v.verify_channel(self.owner, status["id"], "whatsapp", "654321"),
            lambda: v.resend_channel(self.owner, status["id"], "whatsapp"),
        ):
            with self.assertRaises(v.VerificationError) as error:
                operation()
            self.assertEqual(error.exception.code, "invalid_channel")

    def test_email_requires_tls_and_authentication_before_send(self):
        self.live()
        client = MagicMock()
        client.__enter__.return_value = client
        client.send_message.return_value = {}
        with patch.object(v.smtplib, "SMTP_SSL", return_value=client) as smtp:
            self.assertEqual(v._send_email(self.email, "123456"), ("accepted", None, None))
        self.assertIn("context", smtp.call_args.kwargs)
        client.login.assert_called_once_with("mailer", "test-smtp-secret")
        message = client.send_message.call_args.args[0]
        self.assertEqual(message["To"], self.email)
        self.assertIn("123456", message.get_content())
        self.assertNotIn("WhatsApp", message.get_content())

    def test_legacy_whatsapp_queue_is_cancelled_without_network_call(self):
        self.live()
        status = self.start()
        challenge = db.session.get(v.BookingChallenge, status["id"])
        db.session.add(v.BookingCode(challenge_id=challenge.id, channel="whatsapp",
            code_hash="legacy-hash", generation=1, attempts=5, delivery_status="queued"))
        db.session.add(v.BookingDelivery(id="f" * 32, challenge_id=challenge.id,
            channel="whatsapp", generation=1, recipient_cipher=seal(self.phone),
            code_cipher=seal("654321"), expires_at=challenge.expires_at))
        db.session.commit()
        with patch.object(v, "_send_email", return_value=("accepted", None, None)) as email_sender, \
             patch.object(v, "_send_whatsapp") as whatsapp_sender:
            v.work_once()
        email_sender.assert_called_once()
        whatsapp_sender.assert_not_called()
        old_delivery = db.session.get(v.BookingDelivery, "f" * 32)
        self.assertEqual(old_delivery.status, "cancelled")
        self.assertEqual(old_delivery.error_code, "channel_disabled")
        self.assertEqual(old_delivery.code_cipher, "")
        self.assertEqual(old_delivery.recipient_cipher, "")
        current = v.challenge_status(self.owner, challenge.id)
        self.assertEqual(current["status"], "pending")
        self.assertNotIn("whatsapp", current)

    def test_legacy_whatsapp_state_does_not_replace_or_block_email_verification(self):
        status = self.start()
        legacy = v.BookingCode(challenge_id=status["id"], channel="whatsapp",
            code_hash="legacy-hash", generation=1, attempts=0,
            verified_at=v.utcnow(), delivery_status="accepted")
        db.session.add(legacy)
        db.session.commit()
        with self.assertRaises(v.VerificationError) as error:
            v.consume_verified(self.owner, status["id"], self.binding)
        self.assertEqual(error.exception.code, "not_verified")
        legacy.verified_at = None
        legacy.attempts = v.MAX_ATTEMPTS
        db.session.commit()
        self.assertEqual(v.verify_channel(self.owner, status["id"], "email", "123456")["status"], "verified")
        v.consume_verified(self.owner, status["id"], self.binding)
        db.session.commit()
        self.assertIsNotNone(db.session.get(v.BookingChallenge, status["id"]).consumed_at)

    def test_cellphone_remains_bound_but_is_not_an_otp_quota_recipient(self):
        status = self.start()
        old_phone = self.phone
        self.phone = "+573009998877"
        replacement = self.start()
        self.assertNotEqual(replacement["id"], status["id"])
        self.assertEqual(v.challenge_status(self.owner, status["id"])["status"], "expired")
        # Different emails using the same contact number have independent quotas.
        self.phone = old_phone
        for index in range(6):
            self.email = f"another-{index}@example.org"
            self.start(owner=f"different-owner-{index}")


def smtplib_error():
    import smtplib
    return smtplib.SMTPServerDisconnected("test-only disconnect")


if __name__ == "__main__":
    unittest.main()
