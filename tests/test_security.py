import unittest
from flask import g
from app import create_app
from auth import User
from extensions import db
import clinic
class Security(unittest.TestCase):
    def setUp(self):
        self.app=create_app({"TESTING":True,"WTF_CSRF_ENABLED":True});self.ctx=self.app.app_context();self.ctx.push()
        db.create_all();clinic.seed_demo()
        u=User(username="equipo",role="recepcion");u.set_password("Solo para prueba de sesión");db.session.add(u);db.session.commit()
        self.client=self.app.test_client();self.uid=u.id;self.rev=u.revision
    def tearDown(self):db.session.remove();db.engine.dispose();self.ctx.pop()
    def test_anonymous_denied_and_database_probe(self):
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint.startswith("panel.") and not rule.arguments and "GET" in rule.methods:
                with self.subTest(url=rule.rule):self.assertEqual(self.client.get(rule.rule).status_code,302)
        self.assertEqual(self.client.get("/healthz").json,{"status":"ok"})
    def test_csrf_login_and_logout(self):
        self.assertEqual(self.client.post("/login",data={"username":"equipo","password":"Solo para prueba de sesión"}).status_code,400)
        import re
        token=re.search(r'name="csrf_token"[^>]*value="([^"]+)"',self.client.get("/login").get_data(as_text=True)).group(1)
        login=self.client.post("/login",data={"username":"equipo","password":"Solo para prueba de sesión","csrf_token":token})
        self.assertEqual(login.status_code,302);self.assertEqual(self.client.post("/logout").status_code,400)
        self.assertEqual(self.client.get("/").status_code,200)
    def test_revocation_and_private_headers(self):
        with self.client.session_transaction() as s:s.update(uid=self.uid,rev=self.rev)
        self.assertEqual(self.client.get("/").status_code,200)
        u=db.session.get(User,self.uid);u.set_password("Nueva contraseña larga");db.session.commit()
        r=self.client.get("/");self.assertEqual(r.status_code,302);self.assertEqual(r.headers["Cache-Control"],"no-store")

    def test_https_forms_keep_same_origin_referrer_and_strict_csrf(self):
        import re
        base = "https://dentigo.test"
        page = self.client.get("/login", base_url=base)
        self.assertEqual(page.headers["Referrer-Policy"], "same-origin")
        token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page.get_data(as_text=True)).group(1)
        data = {"username": "equipo", "password": "Solo para prueba de sesión", "csrf_token": token}
        self.assertEqual(self.client.post("/login", base_url=base, data=data).status_code, 400)
        self.assertEqual(self.client.post("/login", base_url=base, data=data,
                                         headers={"Referer": "https://another.test/"}).status_code, 400)
        response = self.client.post("/login", base_url=base, data=data,
                                    headers={"Referer": base + "/login"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/", base_url=base).status_code, 200)
