"""Factoría Flask compartida por el servidor, el worker y las pruebas."""
import os,secrets,logging
from pathlib import Path
from datetime import timedelta
from flask import Flask, request
from sqlalchemy import text
from sqlalchemy.engine import make_url
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from extensions import csrf,db

def create_app(config=None):
    root=Path(__file__).resolve().parent
    load_dotenv(root/".env",override=False)
    opts=dict(config or {})
    testing=opts.get("TESTING",False)
    app=Flask(__name__)
    app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY"),DATA_KEY=os.environ.get("DATA_KEY"),INDEX_KEY=os.environ.get("INDEX_KEY"),SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL"),SQLALCHEMY_TRACK_MODIFICATIONS=False,MAX_CONTENT_LENGTH=1024*1024,SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Lax",PERMANENT_SESSION_LIFETIME=timedelta(hours=8),SESSION_COOKIE_SECURE=os.getenv("HTTPS_ONLY")=="1",WTF_CSRF_TIME_LIMIT=8*3600)
    for key in ("WA_ENABLED","WA_PHONE_NUMBER_ID","WA_VERIFY_TOKEN","WA_APP_SECRET","WA_ACCESS_TOKEN","WA_GRAPH_VERSION","WA_REMINDER_TEMPLATE","WA_TEMPLATE_LANG"):
        if key in os.environ:app.config[key]=os.environ[key]
    for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI"):
        if key in os.environ:
            app.config[key] = os.environ[key]
    for key in ("BOOKING_VERIFICATION_MODE", "BOOKING_SMTP_HOST", "BOOKING_SMTP_PORT",
                "BOOKING_SMTP_SECURITY", "BOOKING_SMTP_USERNAME", "BOOKING_SMTP_PASSWORD",
                "BOOKING_SMTP_FROM", "BOOKING_WA_SENDER", "WA_OTP_TEMPLATE", "WA_OTP_LANG"):
        if key in os.environ:
            app.config[key] = os.environ[key]
    if testing:app.config.update(SECRET_KEY=secrets.token_hex(32),DATA_KEY=Fernet.generate_key().decode(),INDEX_KEY=secrets.token_hex(32),SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",WTF_CSRF_ENABLED=False)
    app.config.update(opts)
    if not all(app.config.get(k) for k in ("SECRET_KEY","INDEX_KEY","DATA_KEY","SQLALCHEMY_DATABASE_URI")):raise RuntimeError("Primero ejecuta python3 iniciar.py para preparar DentiGO.")
    if str(app.config["SQLALCHEMY_DATABASE_URI"]).startswith("mysql"):
        uri=make_url(app.config["SQLALCHEMY_DATABASE_URI"])
        remote=not uri.query.get("unix_socket") and uri.host not in (None,"localhost","127.0.0.1","::1")
        if not testing and remote and not os.environ.get("DB_TLS_CA"):
            raise RuntimeError("Para conectar MySQL remoto configura DB_TLS_CA con la CA que autentica el servidor.")
        engine={"pool_pre_ping":True,"pool_recycle":1500,"isolation_level":"READ COMMITTED","hide_parameters":True,"pool_size":12,"max_overflow":40}
        if os.getenv("DB_TLS_CA"):engine["connect_args"]={"ssl_ca":os.environ["DB_TLS_CA"],"ssl_verify_cert":True,"ssl_verify_identity":True}
        app.config.setdefault("SQLALCHEMY_ENGINE_OPTIONS",engine)
    elif not testing:raise RuntimeError("DentiGO requiere una base de datos MySQL.")
    db.init_app(app);csrf.init_app(app)
    from auth import bp as auth
    import clinic
    from panel import bp as panel
    from whatsapp import bp as wa
    from insights import bp as insights
    from operations import bp as ops
    from portal import bp as portal
    from calendar_export import bp as calendar_export
    from cuenta_paciente import bp as cuenta
    from paciente import bp as paciente
    from paciente_info import bp as paciente_info
    from pagos_paciente import bp as pagos
    from vinculos_paciente import bp as vinculos
    from google_calendar_auth import bp as google_calendar
    from sender_settings import bp as senders
    import booking_verification
    import appointment_email
    import professional_registry
    for blueprint in (insights,ops,portal,calendar_export,cuenta,paciente,paciente_info,pagos,vinculos,google_calendar,senders):
        app.register_blueprint(blueprint)
    app.register_blueprint(auth);app.register_blueprint(panel);app.register_blueprint(wa);csrf.exempt(wa)
    @app.get("/healthz")
    def health():
        try:db.session.execute(text("SELECT 1"));return {"status":"ok"}
        except Exception:db.session.rollback();return {"status":"unavailable"},503
    @app.after_request
    def headers(r):
        r.headers.update({"X-Content-Type-Options":"nosniff","Referrer-Policy":"same-origin","X-Frame-Options":"DENY","Cache-Control":"no-store","Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"})
        if request.endpoint in {"google_calendar.detail", "google_calendar.connect"}:
            r.headers["Content-Security-Policy"] = r.headers["Content-Security-Policy"].replace(
                "form-action 'self';", "form-action 'self' https://accounts.google.com;")
        if app.config['SESSION_COOKIE_SECURE']:r.headers['Strict-Transport-Security']='max-age=31536000'
        return r
    @app.errorhandler(500)
    def fail(_):
        db.session.rollback()
        return "No fue posible completar la operación. Actualiza la vista e inténtalo de nuevo.",500
    # Nunca escribir consultas, cuerpos ni valores del paciente ante fallos.
    if not testing:
        app.logger.disabled=True
        logging.getLogger("sqlalchemy.engine").setLevel(logging.CRITICAL)
    return app
