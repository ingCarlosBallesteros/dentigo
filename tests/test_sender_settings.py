import unittest

from app import create_app
from auth import User
from booking_verification import BookingCode, BookingDelivery, configuration_status, start_challenge
from extensions import db
from sender_settings import SenderSetting, get_setting, put_setting


class SenderSettingsTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "BOOKING_VERIFICATION_MODE": "live"})
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.admin = User(username="admin", role="admin", password_hash="fixture")
        self.reception = User(username="reception", role="recepcion", password_hash="fixture")
        db.session.add_all([self.admin, self.reception])
        db.session.commit()
        self.client = self.app.test_client()
        self.login(self.admin)

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()

    def login(self, user):
        with self.client.session_transaction() as state:
            state.clear()
            state.update(uid=user.id, rev=user.revision)

    def save_email(self, **extra):
        return self.client.post("/configuracion/verificacion", data={
            "channel": "email", "email": "sender@gmail.com", "app_password": "abcdefghijklmnop", **extra})

    def save_whatsapp(self, **extra):
        return self.client.post("/configuracion/verificacion", data={
            "channel": "whatsapp", "sender": "3135937125", "phone_id": "1234567890",
            "version": "v25.0", "template": "dentigo_codigo", "language": "es_CO",
            "access_token": "private-meta-token-" + "X" * 30, **extra})

    def test_credentials_stay_encrypted_and_never_echo_back(self):
        self.assertEqual(self.save_email().status_code, 302)
        self.assertEqual(get_setting("BOOKING_SMTP_PASSWORD"), "abcdefghijklmnop")
        self.assertNotIn("abcdefghijklmnop", db.session.get(SenderSetting, "BOOKING_SMTP_PASSWORD").value_cipher)
        page = self.client.get("/configuracion/verificacion").get_data(as_text=True)
        self.assertNotIn("abcdefghijklmnop", page)
        self.assertIn("Credencial guardada", page)
        self.assertEqual(get_setting("BOOKING_SMTP_HOST"), "smtp.gmail.com")
        self.assertEqual(get_setting("BOOKING_SMTP_SECURITY"), "ssl")
        self.assertEqual(self.save_email(app_password="").status_code, 302)
        self.assertEqual(get_setting("BOOKING_SMTP_PASSWORD"), "abcdefghijklmnop")

    def test_changing_account_requires_its_credential_and_errors_dont_leak(self):
        self.save_email()
        response = self.save_email(email="other@gmail.com", app_password="")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(get_setting("BOOKING_SMTP_FROM"), "sender@gmail.com")
        response = self.save_email(email="bad\r\nBcc: attacker@example.org", app_password="secret-incorrect")
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("secret-incorrect", response.get_data(as_text=True))
        self.assertEqual(get_setting("BOOKING_SMTP_FROM"), "sender@gmail.com")

    def test_admin_only_and_csrf(self):
        self.login(self.reception)
        self.assertEqual(self.client.get("/configuracion/verificacion").status_code, 403)
        self.assertEqual(self.save_email().status_code, 403)
        self.login(self.admin)
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.assertEqual(self.save_email().status_code, 400)
        self.assertEqual(SenderSetting.query.count(), 0)

    def test_email_alone_is_ready_and_creates_only_one_delivery(self):
        self.assertFalse(configuration_status()["ready"])
        self.assertEqual(self.save_email().status_code, 302)
        self.assertEqual(configuration_status(), {
            "ready": True, "simulation": False, "email": True, "whatsapp": False})
        status = start_challenge("email-only-test", {}, "patient@example.com", "+573135937125")
        db.session.commit()
        self.assertIn("email", status)
        self.assertNotIn("whatsapp", status)
        self.assertEqual(BookingCode.query.one().channel, "email")
        self.assertEqual(BookingDelivery.query.one().channel, "email")
        page = self.client.get("/configuracion/verificacion").get_data(as_text=True)
        self.assertIn('name="channel" value="email"', page)
        self.assertNotIn('name="channel" value="whatsapp"', page)
        self.assertNotIn("WhatsApp Business", page)
        self.assertNotIn('name="access_token"', page)

    def test_legacy_whatsapp_form_cannot_reactivate_or_replace_secrets(self):
        self.save_email()
        token = "preserved-private-meta-token-" + "X" * 30
        legacy = {"WA_ENABLED": "0", "WA_ACCESS_TOKEN": token,
                  "WA_PHONE_NUMBER_ID": "1234567890", "WA_OTP_TEMPLATE": "old_template"}
        for key, value in legacy.items():
            put_setting(key, value)
        db.session.commit()
        old_ciphers = {row.key: row.value_cipher for row in SenderSetting.query.all()}
        response = self.save_whatsapp(wa_enabled="1", template="new_template")
        self.assertEqual(response.status_code, 422)
        page = response.get_data(as_text=True)
        self.assertIn("únicamente por correo electrónico", page)
        self.assertNotIn(token, page)
        self.assertNotIn("private-meta-token-", page)
        self.assertEqual(old_ciphers, {row.key: row.value_cipher for row in SenderSetting.query.all()})
        self.assertEqual(get_setting("BOOKING_SMTP_PASSWORD"), "abcdefghijklmnop")
        self.assertTrue(configuration_status()["ready"])

    def test_saved_whatsapp_credentials_do_not_enable_verification_without_email(self):
        for key, value in {"WA_ENABLED": "1", "WA_ACCESS_TOKEN": "legacy-token",
                           "WA_PHONE_NUMBER_ID": "1234567890", "WA_GRAPH_VERSION": "v25.0",
                           "WA_OTP_TEMPLATE": "legacy_template"}.items():
            put_setting(key, value)
        db.session.commit()
        self.assertEqual(configuration_status(), {
            "ready": False, "simulation": False, "email": False, "whatsapp": False})
        page = self.client.get("/configuracion/verificacion").get_data(as_text=True)
        self.assertIn("Pendiente de conectar Gmail", page)
        self.assertNotIn("legacy-token", page)
        self.assertNotIn("wa-enabled", page)


if __name__ == "__main__":
    unittest.main()
