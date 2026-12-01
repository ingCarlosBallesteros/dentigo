"""Sesiones de personal con autorización en servidor y limitación de intentos."""
import functools,time,threading,secrets
from datetime import datetime, timezone
from flask import Blueprint, abort, g, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash,check_password_hash
from extensions import db
bp=Blueprint("auth",__name__)
class User(db.Model):
    __tablename__="staff_users"
    id=db.Column(db.Integer,primary_key=True)
    username=db.Column(db.String(80),unique=True,nullable=False)
    password_hash=db.Column(db.String(255),nullable=False)
    role=db.Column(db.String(12),nullable=False)
    enabled=db.Column(db.Boolean,nullable=False,default=True)
    revision=db.Column(db.Integer,nullable=False,default=1)
    def set_password(self,v):
        if not 12<=len(v)<=200: raise ValueError("La contraseña debe tener entre 12 y 200 caracteres.")
        self.password_hash=generate_password_hash(v)
        self.revision=(self.revision or 0)+1

_lock=threading.Lock()
_attempts={}
_dummy=generate_password_hash(secrets.token_urlsafe(26))

@bp.before_app_request
def identify():
    g.user=None
    if session.get("uid"):
        u=db.session.get(User,session["uid"])
        if u and u.enabled and u.revision==session.get("rev"): g.user=u
        else: session.clear()

def staff_required(fn):
    @functools.wraps(fn)
    def protected(*a,**kw):
        if not g.user: return redirect(url_for("portal.home" if request.endpoint=="panel.dashboard" else "auth.login"))
        return fn(*a,**kw)
    return protected
def admin_required(fn):
    @functools.wraps(fn)
    @staff_required
    def protected(*a,**kw):
        if g.user.role!="admin": abort(403)
        return fn(*a,**kw)
    return protected
@bp.route("/login",methods=["POST","GET"])
def login():
    if g.user:return redirect(url_for("panel.dashboard"))
    if request.method=="GET":return render_template("login.html")
    key=request.remote_addr or "local"
    now=time.monotonic()
    with _lock:
        for k in list(_attempts):
            if not _attempts[k] or _attempts[k][-1]<now-300: del _attempts[k]
        arr=[t for t in _attempts.get(key,[]) if t>now-300]
        if len(arr)>=10: return render_template("login.html",error="Demasiados intentos. Intenta de nuevo en cinco minutos."),429
        _attempts[key]=arr+[now]
    u=User.query.filter_by(username=request.form.get("username","").strip().lower()[:80]).first()
    pwd=request.form.get("password","")
    ok=len(pwd)<=200 and check_password_hash(u.password_hash if u else _dummy,pwd)
    if not (ok and u and u.enabled):return render_template("login.html",error="Usuario o contraseña incorrectos."),401
    session.clear();session.update(uid=u.id,rev=u.revision);session.permanent=True
    with _lock:_attempts.pop(key,None)
    return redirect(url_for("panel.dashboard"))
@bp.post("/logout")
@staff_required
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
