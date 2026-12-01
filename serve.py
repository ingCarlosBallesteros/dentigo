import argparse,contextlib,fcntl,os,secrets,signal,socket,sys,threading,time,webbrowser
from pathlib import Path
from ipaddress import ip_address
from dotenv import load_dotenv
from runtime import ROOT,LOCAL,load_keys,env_defaults,mysql_server,private_write

def proxy_settings():
    """Acepta cabeceras reenviadas únicamente desde un proxy local configurado."""
    configured = os.getenv("DENTIGO_TRUSTED_PROXY", "").strip()
    if not configured:
        return {}
    try:
        address = ip_address(configured)
    except ValueError as exc:
        raise RuntimeError("DENTIGO_TRUSTED_PROXY debe ser una IP loopback válida, como 127.0.0.1.") from exc
    if not address.is_loopback:
        raise RuntimeError("DENTIGO_TRUSTED_PROXY debe ser una dirección loopback.")
    return {
        "trusted_proxy": str(address),
        "trusted_proxy_count": 1,
        "trusted_proxy_headers": {"x-forwarded-for", "x-forwarded-proto"},
    }

def initialize(app):
    from extensions import db
    from auth import User
    from clinic import settings,seed_demo
    from contenido_consultorio import aplicar_contenido
    from datos_consultorio import actualizar_confirmacion_correo
    with app.app_context():
        db.create_all()
        cargar_catalogo = os.getenv("DEMO_SEED", "1") == "1"
        if not User.query.first():
            password=secrets.token_urlsafe(18)
            u=User(username="admin",role="admin");u.set_password(password)
            db.session.add(u)
            if cargar_catalogo:seed_demo()
            else:settings()
            private_write(LOCAL/"primer-acceso.txt","Usuario: admin\nContraseña: "+password+"\nGuarda la contraseña en tu gestor de contraseñas.\n")
        if cargar_catalogo:
            aplicar_contenido()
        actualizar_confirmacion_correo()
        db.session.commit()

def jobs(app,stop,managed):
    from extensions import db
    from whatsapp import work_once
    from backups import daily_backup
    from google_calendar_sync import work_once as sync_calendars
    while not stop.is_set():
        with app.app_context():
            try:
                work_once()
            except Exception as e:
                db.session.rollback();print("Worker: reintento pendiente ("+type(e).__name__+").",flush=True)
            finally:db.session.remove()
        with app.app_context():
            try:
                sync_calendars()
            except Exception as e:
                db.session.rollback()
                print("Google Calendar: reintento pendiente (" + type(e).__name__ + ").", flush=True)
            finally:
                db.session.remove()
        if managed:
            try:daily_backup()
            except Exception as e:print("Respaldo pendiente ("+type(e).__name__+").",flush=True)
        stop.wait(2)


def verification_jobs(app, stop):
    """El envío de códigos no retrasa la sincronización con Google Calendar."""
    from extensions import db
    from booking_verification import work_once
    while not stop.is_set():
        with app.app_context():
            try:
                work_once()
            except Exception as exc:
                db.session.rollback()
                print("Códigos de cita: reintento pendiente (" + type(exc).__name__ + ").", flush=True)
            finally:
                db.session.remove()
        stop.wait(2)

def appointment_email_jobs(app, stop):
    """Las confirmaciones se envían después de guardar la cita, en su propia cola."""
    from extensions import db
    from appointment_email import work_once
    while not stop.is_set():
        with app.app_context():
            try:
                work_once()
            except Exception as exc:
                db.session.rollback()
                print("Correo de cita: reintento pendiente (" + type(exc).__name__ + ").", flush=True)
            finally:
                db.session.remove()
        stop.wait(2)

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description="DentiGO · Consultorio")
    parser.add_argument("--no-browser",action="store_true");parser.add_argument("--port",type=int,default=8765)
    args=parser.parse_args()
    load_dotenv(ROOT/".env")
    proxy = proxy_settings()
    LOCAL.mkdir(mode=0o700,parents=True,exist_ok=True)
    lock=(LOCAL/"ejecucion.lock").open("a")
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        try:port=int((LOCAL/"puerto").read_text().strip())
        except (ValueError,OSError):port=args.port
        if not 1<=port<=65535:port=8765
        url=f"http://127.0.0.1:{port}"
        print("DentiGO ya está en marcha: "+url)
        if not args.no_browser:webbrowser.open(url)
        return
    keys=load_keys();managed=not os.getenv("DATABASE_URL");env_defaults(keys)
    if os.getenv("WA_ENABLED","0").lower() in {"1","true","yes","on"} and os.getenv("DEMO_SEED","1")!="0":raise RuntimeError("Antes de habilitar WhatsApp, configura DEMO_SEED=0 y revisa el catálogo, las políticas y los datos del consultorio.")
    from app import create_app
    from waitress import create_server
    app=create_app()
    from whatsapp import enabled,ready,cfg
    with app.app_context():
        if enabled() and not (ready() and cfg('REMINDER_TEMPLATE')):
            raise RuntimeError("WhatsApp está habilitado sin todos los valores requeridos. Completa .env según docs/WhatsApp.md.")
    with mysql_server(keys) if managed else contextlib.nullcontext():
        initialize(app)
        srv=create_server(app,host="127.0.0.1",port=args.port,threads=12,clear_untrusted_proxy_headers=True,max_request_body_size=1024*1024,ident="DentiGO",**proxy)
        private_write(LOCAL/"puerto",str(srv.effective_port))
        stop=threading.Event()
        worker=threading.Thread(target=jobs,args=(app,stop,managed),daemon=True);worker.start()
        verification_worker=threading.Thread(target=verification_jobs,args=(app,stop),daemon=True);verification_worker.start()
        appointment_email_worker=threading.Thread(target=appointment_email_jobs,args=(app,stop),daemon=True);appointment_email_worker.start()
        url=f"http://127.0.0.1:{srv.effective_port}"
        print("\nDentiGO está listo: "+url+"\nAcceso inicial en: "+str(LOCAL/"primer-acceso.txt")+"\nMantén abierta esta ventana. Control+C cierra el consultorio.",flush=True)
        if not args.no_browser:webbrowser.open(url)
        def stopping(*_):raise KeyboardInterrupt
        signal.signal(signal.SIGTERM,stopping)
        try:srv.run()
        except KeyboardInterrupt:pass
        finally:stop.set();srv.close();worker.join(timeout=30);verification_worker.join(timeout=30);appointment_email_worker.join(timeout=30)
if __name__=="__main__":main()
