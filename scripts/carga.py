"""RNF-01: carga de 50 conversaciones independientes sobre MySQL real y endpoint Flask."""
import argparse, concurrent.futures, json, math, os, platform, statistics, sys, threading, time
from pathlib import Path
from uuid import uuid4
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy.engine import make_url
from sqlalchemy import text
from app import create_app
from auth import User
from extensions import db
from clinic import seed_demo

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--seconds',type=int,default=900);ap.add_argument('--users',type=int,default=50)
    ap.add_argument('--output',type=Path,default=Path('carga.json'));a=ap.parse_args()
    if not 1<=a.users<=200 or not 1<=a.seconds<=10800:ap.error('Parámetros fuera de rango')
    url=os.environ.get('LOAD_DATABASE_URL')
    if not url or make_url(url).database!='dentigo_load' or make_url(url).get_backend_name()!='mysql':
        ap.error('Usa LOAD_DATABASE_URL de un esquema MySQL aislado llamado dentigo_load.')
    from cryptography.fernet import Fernet
    # Claves de prueba estables en cada ejecución para que los mismos índices sigan siendo válidos.
    app=create_app(dict(TESTING=True,SQLALCHEMY_DATABASE_URI=url,WA_ENABLED='0',SQLALCHEMY_ENGINE_OPTIONS={
        'pool_size':a.users,'max_overflow':5,'pool_pre_ping':True,'isolation_level':'READ COMMITTED','hide_parameters':True}))
    run=uuid4().hex
    with app.app_context():
        db.create_all();seed_demo()
        staff=User(username='carga-'+run,role='reception');staff.set_password(uuid4().hex)
        db.session.add(staff);db.session.commit();uid=staff.id;rev=staff.revision
        version=db.session.execute(text('SELECT VERSION()')).scalar()
    # Cada usuario mantiene su cookie y tiene una identidad simulada distinta.
    start=time.monotonic();end=start+a.seconds
    results=[];errors=[];locker=threading.Lock();barrier=threading.Barrier(a.users)
    def perform(i):
        client=app.test_client()
        with client.session_transaction() as sess:
            sess.update(uid=uid,rev=rev,demo_number=str(370000000000+int(run[:6],16)*1000+i))
        barrier.wait()
        count=0
        while time.monotonic()<end:
            command=('servicios','preguntas','mis citas','planes')[count%4]
            before=time.perf_counter();ok=False
            try:
                r=client.post('/simulador/mensaje',json={'text':command,'id':str(uuid4())})
                obj=r.get_json(silent=True) or {}
                ok=r.status_code==200 and bool(obj.get('reply'))
            except Exception:pass
            delta=1000*(time.perf_counter()-before)
            with locker:
                results.append(delta)
                if not ok:errors.append(1)
            count+=1
            time.sleep(max(0,min(10,end-time.monotonic())))
    resource={'os':platform.platform(),'arquitectura':platform.machine(),'cpu_logicos':os.cpu_count(),'python':platform.python_version(),'mysql':version}
    def save(final=False):
        with locker:arr=sorted(results);error_count=len(errors)
        elapsed=round(time.monotonic()-start,2)
        report={'completa':final,'utc':datetime.now(timezone.utc).isoformat(),'usuarios':a.users,'segundos':elapsed,
                'solicitudes':len(arr),'errores':error_count,'p95_ms':round(arr[math.ceil(len(arr)*.95)-1],2) if arr else None,
                'p50_ms':round(statistics.median(arr),2) if arr else None,'recursos':resource,
                'alcance':'Endpoint Flask con test_client, MySQL real, datos ficticios, excluye red externa, proxy y entrega de WhatsApp.'}
        report['cumple_umbral']=bool(final and elapsed>=900 and a.users>=50 and len(arr)>=500 and not error_count and report['p95_ms']<=3000)
        tmp=a.output.with_suffix('.tmp');tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');tmp.replace(a.output)
        return report
    with concurrent.futures.ThreadPoolExecutor(a.users) as pool:
        tasks=[pool.submit(perform,i) for i in range(a.users)]
        while not all(t.done() for t in tasks):
            time.sleep(min(10,max(1,end-time.monotonic())));save()
        for t in tasks:t.result()
    report=save(True)
    print(json.dumps(report,ensure_ascii=False))
    if errors:sys.exit(1)
if __name__=='__main__':main()
