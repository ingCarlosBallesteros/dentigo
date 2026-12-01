"""Ensayo de restauración en esquema nuevo. Mantén DentiGO ejecutándose."""
import json,sys,time
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from runtime import ROOT,load_keys,env_defaults,sock
from backups import backup,restore_copy
from app import create_app
from extensions import db
from auth import User
from sqlalchemy import URL,func,inspect,select,text
import clinic as c
def main():
    keys=load_keys();env_defaults(keys)
    then=time.monotonic()
    path=backup();begin=time.monotonic();copy=restore_copy(path)
    uri=URL.create('mysql+pymysql',username='root',password=keys['root'],database=copy,query={'unix_socket':sock(),'charset':'utf8mb4'})
    # No se muestran credenciales. La app de verificación solo lee la copia.
    app=create_app({'SQLALCHEMY_DATABASE_URI':uri.render_as_string(hide_password=False)})
    with app.app_context():
        health=app.test_client().get('/healthz')
        assert health.status_code==200
        user=db.session.scalar(select(User).where(User.role=='admin',User.enabled.is_(True)).limit(1))
        assert user and c.settings().timezone
        for patient in db.session.scalars(select(c.Patient).limit(10)):
            assert patient.name and patient.phone
        tables=len(inspect(db.engine).get_table_names())
        assert tables>=15
        with app.test_client() as client:
            with client.session_transaction() as s:s.update(uid=user.id,rev=user.revision)
            assert client.get('/').status_code==200
        version=db.session.scalar(text('SELECT VERSION()'))
    print(json.dumps({'fecha_utc':datetime.now(timezone.utc).isoformat(),'mysql':version,'alcance':'Restauración aislada sobre el mismo Mac. Verificada lectura MySQL, sesión autorizada y panel; no simula pérdida física del equipo.', 'tablas_recuperadas':tables,'respaldo_bytes':path.stat().st_size,'segundos_crear_respaldo':round(begin-then,3),'segundos_restaurar_y_verificar':round(time.monotonic()-begin,3),'esquema_recuperado':copy,'resultado':'ok'},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
