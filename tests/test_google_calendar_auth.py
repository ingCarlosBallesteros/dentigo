"""Autorizaciones de Google con identidad, permisos y consumo único."""
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
import unittest
from unittest.mock import Mock, patch
from sqlalchemy import update

from app import create_app
from auth import User
import clinic
from extensions import db
from google_calendar_auth import CALENDAR_SCOPE, GoogleOAuthAttempt, save_email
from google_calendar_sync import GoogleCalendarConnection
from privacy import open_text, seal
from professional_registry import ProfessionalArchive


def response(payload, status=200):
    return Mock(status_code=status, json=Mock(return_value=payload))


class GoogleAuthorization(unittest.TestCase):
    def setUp(self):
        self.app = create_app(dict(
            TESTING=True, GOOGLE_CLIENT_ID="test-client", GOOGLE_CLIENT_SECRET="test-secret",
            GOOGLE_REDIRECT_URI="https://dentigo.example/google-calendar/callback",
        ))
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        clinic.seed_demo()
        self.professional = clinic.professionals()[0]
        save_email(self.professional, "odontologo@example.com")
        self.admin = User(username="admin-google", role="admin")
        self.admin.set_password("Cuenta para prueba Google")
        self.reception = User(username="recepcion-google", role="recepcion")
        self.reception.set_password("Cuenta recepción para prueba")
        db.session.add_all([self.admin, self.reception])
        db.session.commit()
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session.update(uid=self.admin.id, rev=self.admin.revision)
        self.path = f"/google-calendar/{self.professional.id}"

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.ctx.pop()

    def begin(self, client=None):
        result = (client or self.client).post(self.path + "/connect")
        self.assertEqual(result.status_code, 302)
        parsed = urlsplit(result.location)
        self.assertEqual(parsed.netloc, "accounts.google.com")
        query = parse_qs(parsed.query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertIn(CALENDAR_SCOPE, query["scope"][0])
        self.assertEqual(query["access_type"], ["offline"])
        return query["state"][0]

    def token(self, **changes):
        value = dict(access_token="access-token", refresh_token="refresh-token",
                     scope="openid email " + CALENDAR_SCOPE, expires_in=3600)
        value.update(changes)
        return response(value)

    def identity(self, **changes):
        value = dict(email="odontologo@example.com", email_verified=True, sub="google-identity")
        value.update(changes)
        return response(value)

    def connection(self):
        return db.session.get(GoogleCalendarConnection, self.professional.id, populate_existing=True)

    def test_identity_tokens_and_state_are_bound_to_authorized_browser(self):
        state = self.begin()
        other = self.app.test_client()
        with other.session_transaction() as session:
            session.update(uid=self.admin.id, rev=self.admin.revision)
        callback = "/google-calendar/callback?state=" + state + "&code=authorization-code"
        with patch("google_calendar_auth.requests.post") as post, patch("google_calendar_auth.requests.get") as get:
            self.assertEqual(other.get(callback).status_code, 400)
            post.assert_not_called()
            post.side_effect = [self.token(), response({"id": "calendar-google"})]
            get.return_value = self.identity()
            result = self.client.get(callback)
            self.assertEqual(result.status_code, 302)
            token_data = post.call_args_list[0].kwargs["data"]
            self.assertEqual(token_data["code"], "authorization-code")
            self.assertGreaterEqual(len(token_data["code_verifier"]), 43)
            self.assertEqual(post.call_count, 2)
            post.reset_mock()
            self.assertEqual(self.client.get(callback).status_code, 400)
            post.assert_not_called()
        connection = self.connection()
        self.assertEqual(connection.status, "connected")
        self.assertEqual(connection.calendar_id, "calendar-google")
        self.assertEqual(open_text(connection.refresh_token_cipher), "refresh-token")
        self.assertNotIn("refresh-token", connection.refresh_token_cipher)
        self.assertEqual(GoogleOAuthAttempt.query.filter_by(used=True).count(), 1)

    def test_different_account_missing_permission_and_expired_state_are_rejected(self):
        state = self.begin()
        with patch("google_calendar_auth.requests.post", return_value=self.token()) as post:
            with patch("google_calendar_auth.requests.get", return_value=self.identity(email="otra@example.com")):
                self.client.get("/google-calendar/callback", query_string=dict(state=state, code="code"))
            self.assertEqual(post.call_count, 1)
        self.assertEqual(self.connection().status, "pending")
        self.assertIsNone(self.connection().refresh_token_cipher)
        state = self.begin()
        with patch("google_calendar_auth.requests.post", return_value=self.token(scope="openid email")):
            with patch("google_calendar_auth.requests.get") as get:
                self.client.get("/google-calendar/callback", query_string=dict(state=state, code="code"))
                get.assert_not_called()
        state = self.begin()
        GoogleOAuthAttempt.query.filter_by(used=False).update(
            {"expires_at": clinic.utcnow() - timedelta(minutes=1)})
        db.session.commit()
        with patch("google_calendar_auth.requests.post") as post:
            self.assertEqual(self.client.get("/google-calendar/callback",
                                            query_string=dict(state=state, code="code")).status_code, 400)
            post.assert_not_called()

    def test_reconnecting_reuses_calendar_and_disconnecting_forgets_credentials(self):
        connection = self.connection()
        connection.status = "connected"
        connection.google_sub = "google-identity"
        connection.calendar_id = "existing@calendar"
        connection.refresh_token_cipher = seal("previous-refresh")
        db.session.commit()
        with self.assertRaisesRegex(ValueError, "Desconecta"):
            save_email(self.professional, "cambio@example.com")
        state = self.begin()
        with patch("google_calendar_auth.requests.post", return_value=self.token(refresh_token=None)) as post:
            with patch("google_calendar_auth.requests.get",
                       side_effect=[self.identity(), response({"id": "existing@calendar"})]):
                self.client.get("/google-calendar/callback", query_string=dict(state=state, code="code"))
            self.assertEqual(post.call_count, 1)
        self.assertEqual(self.connection().calendar_id, "existing@calendar")
        self.assertEqual(open_text(self.connection().refresh_token_cipher), "previous-refresh")
        self.assertEqual(self.client.post(self.path + "/disconnect").status_code, 302)
        self.assertEqual(self.connection().status, "disconnected")
        self.assertIsNone(self.connection().refresh_token_cipher)
        self.assertIsNone(self.connection().access_token_cipher)
        save_email(self.professional, "nuevo@example.com")
        db.session.commit()
        self.assertIsNone(self.connection().calendar_id)
        self.assertIsNone(self.connection().google_sub)

    def test_changed_association_and_retired_professional_cannot_connect(self):
        state = self.begin()
        save_email(self.professional, "nuevo@example.com")
        db.session.commit()
        with patch("google_calendar_auth.requests.post", return_value=self.token()) as post:
            with patch("google_calendar_auth.requests.get", return_value=self.identity()):
                self.client.get("/google-calendar/callback", query_string=dict(state=state, code="code"))
            self.assertEqual(post.call_count, 1)
        self.assertIsNone(self.connection().calendar_id)
        db.session.add(ProfessionalArchive(professional_id=self.professional.id))
        db.session.commit()
        self.assertEqual(self.client.post(self.path + "/connect").status_code, 404)

    def test_admin_only_and_csrf_required(self):
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get(self.path).status_code, 302)
        with anonymous.session_transaction() as session:
            session.update(uid=self.reception.id, rev=self.reception.revision)
        self.assertEqual(anonymous.get(self.path).status_code, 403)
        for action in ("connect", "disconnect", "retry"):
            self.assertEqual(anonymous.post(self.path + "/" + action).status_code, 403)
        self.app.config["WTF_CSRF_ENABLED"] = True
        for action in ("connect", "disconnect", "retry"):
            self.assertEqual(self.client.post(self.path + "/" + action).status_code, 400)
        self.assertEqual(self.client.get(self.path).status_code, 200)

    def test_google_form_and_redirect_allow_only_the_google_authorization_host(self):
        standard = self.client.get("/pacientes").headers["Content-Security-Policy"]
        expected = standard.replace("form-action 'self';",
                                    "form-action 'self' https://accounts.google.com;")
        self.assertNotEqual(standard, expected)
        self.assertEqual(self.client.get(self.path).headers["Content-Security-Policy"], expected)
        redirect_to_google = self.client.post(self.path + "/connect")
        self.assertEqual(urlsplit(redirect_to_google.location).netloc, "accounts.google.com")
        self.assertEqual(redirect_to_google.headers["Content-Security-Policy"], expected)
        self.assertEqual(self.client.get("/login").headers["Content-Security-Policy"], standard)
        self.assertEqual(self.client.get("/google-calendar/callback").headers["Content-Security-Policy"], standard)

    def test_deleted_calendar_is_recreated_and_inactive_professional_can_disconnect(self):
        connection = self.connection()
        connection.status = "reconnect_required"
        connection.google_sub = "google-identity"
        connection.calendar_id = "deleted-calendar"
        db.session.commit()
        state = self.begin()
        with patch("google_calendar_auth.requests.post",
                   side_effect=[self.token(), response({"id": "replacement-calendar"})]) as post:
            with patch("google_calendar_auth.requests.get",
                       side_effect=[self.identity(), response({}, 404)]):
                self.client.get("/google-calendar/callback", query_string=dict(state=state, code="code"))
            self.assertEqual(post.call_count, 2)
        self.assertEqual(self.connection().calendar_id, "replacement-calendar")
        self.professional.active = False
        db.session.commit()
        self.assertEqual(self.client.get(self.path).status_code, 200)
        self.assertEqual(self.client.post(self.path + "/connect").status_code, 404)
        self.assertEqual(self.client.post(self.path + "/disconnect").status_code, 302)
        self.assertEqual(self.connection().status, "disconnected")

    def test_email_edit_and_disconnect_reload_newly_connected_credentials(self):
        cached = self.connection()
        self.assertEqual(cached.status, "pending")
        encrypted = seal("refresh-created-by-callback")
        db.session.execute(update(GoogleCalendarConnection).where(
            GoogleCalendarConnection.professional_id == self.professional.id
        ).values(
            status="connected", refresh_token_cipher=encrypted, access_token_cipher=seal("new-access"),
            google_sub="new-subject", calendar_id="new-calendar",
        ).execution_options(synchronize_session=False))
        self.assertEqual(cached.status, "pending")
        with self.assertRaisesRegex(ValueError, "Desconecta"):
            save_email(self.professional, "otra@example.com")
        self.assertEqual(cached.status, "connected")
        self.assertEqual(cached.email, "odontologo@example.com")
        db.session.commit()

        cached.status = "disconnected"
        cached.access_token_cipher = None
        cached.refresh_token_cipher = None
        db.session.flush()
        db.session.execute(update(GoogleCalendarConnection).where(
            GoogleCalendarConnection.professional_id == self.professional.id
        ).values(
            status="connected", refresh_token_cipher=encrypted, access_token_cipher=seal("new-access"),
        ).execution_options(synchronize_session=False))
        self.assertIsNone(cached.refresh_token_cipher)
        self.assertEqual(self.client.post(self.path + "/disconnect").status_code, 302)
        actual = self.connection()
        self.assertEqual(actual.status, "disconnected")
        self.assertIsNone(actual.refresh_token_cipher)
        self.assertIsNone(actual.access_token_cipher)


if __name__ == "__main__":
    unittest.main()
