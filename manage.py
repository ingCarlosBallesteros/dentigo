"""Administración local: ejecutar con .venv/bin/python manage.py …"""
import argparse,getpass,os,re
from dotenv import load_dotenv
from runtime import ROOT,LOCAL,load_keys,env_defaults
load_dotenv(ROOT/".env")
external=bool(os.getenv("DATABASE_URL"));env_defaults(load_keys())
from app import create_app
from extensions import db
from auth import User
p=argparse.ArgumentParser(description="Administración DentiGO. Mantén la aplicación iniciada.")
sub=p.add_subparsers(dest="cmd",required=True)
u=sub.add_parser("usuario",help="Crear una cuenta o actualizar su contraseña y rol")
u.add_argument("nombre");u.add_argument("--rol",choices=["admin","recepcion"],required=True)
sub.add_parser("respaldo",help="Respaldo cifrado de la instancia privada")
r=sub.add_parser("restaurar-copia",help="Recupera un respaldo en una base SEPARADA");r.add_argument("archivo")
arg=p.parse_args()
if arg.cmd=="usuario":
    name=arg.nombre.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.@-]{2,80}",name):p.error("Nombre de usuario inválido.")
    pwd=getpass.getpass("Contraseña (12 caracteres como mínimo): ")
    if getpass.getpass("Repetir contraseña: ")!=pwd:p.error("Las contraseñas no coinciden.")
    with create_app().app_context():
        from clinic import audit
        u=User.query.filter_by(username=name).first() or User(username=name)
        if u.role=="admin" and arg.rol!="admin" and User.query.filter_by(role="admin",enabled=True).count()==1:p.error("No puedes quitar el último administrador.")
        u.set_password(pwd);u.role=arg.rol;db.session.add(u);db.session.flush();audit("staff.update","local-admin",f"user:{u.id}");db.session.commit()
        if name=="admin":(LOCAL/"primer-acceso.txt").unlink(missing_ok=True)
        print("Cuenta actualizada; las sesiones anteriores quedan invalidadas.")
else:
    if external:p.error("Esta utilidad gestiona la instancia privada; respalda el servidor externo con su administrador.")
    from backups import backup,restore_copy
    print(backup() if arg.cmd=="respaldo" else "Copia recuperada en: "+restore_copy(arg.archivo))
