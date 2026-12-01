"""RNF-06. Ejecutar con DENTIGO_TEST_DB apuntando a un esquema DESECHABLE vacío.
La herramienta no borra tablas y rechaza esquemas ajenos o no vacíos.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import os
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cryptography.fernet import Fernet
from flask import Flask
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from extensions import db
import clinic as c


def main():
    uri=os.getenv('DENTIGO_TEST_DB','')
    if not uri:raise SystemExit('Define DENTIGO_TEST_DB para un esquema MySQL desechable dentigo_test_* vacío.')
    url=make_url(uri)
    if not url.drivername.startswith('mysql') or not (url.database=='dentigo_test' or (url.database or '').startswith('dentigo_test_')):
        raise SystemExit('Se requiere un esquema MySQL desechable con prefijo dentigo_test_.')
    app=Flask(__name__);app.config.update(SQLALCHEMY_DATABASE_URI=uri,DATA_KEY=Fernet.generate_key().decode(),INDEX_KEY=os.urandom(32).hex(),
        SQLALCHEMY_ENGINE_OPTIONS={'isolation_level':'READ COMMITTED','pool_size':12,'max_overflow':20,'pool_timeout':60,'hide_parameters':True})
    db.init_app(app)
    with app.app_context():
        if inspect(db.engine).get_table_names():raise SystemExit('La base de pruebas debe estar vacía. No se modificó.')
        version=db.session.execute(text('SELECT VERSION()')).scalar()
        db.create_all();c.seed_demo();db.session.commit()
        sid=c.active_services()[0].id;pid=c.professionals(sid)[0].id
        day=c.local_today()+timedelta(days=4)
        while day.weekday()>4:day+=timedelta(days=1)
        slots=c.availability(sid,day,pid)
        start=slots[0]['start'];later=slots[-1]['start']
    begin=threading.Barrier(100,timeout=60)
    def attempt(idx):
        with app.app_context():
            phone='sim:'+str(573009000000+idx)
            begin.wait()
            try:
                a=c.book(phone,'Prueba de concurrencia',sid,pid,start);code=a.code;db.session.commit()
                return phone,code
            except ValueError as exc:
                db.session.rollback()
                if 'franja' not in str(exc):raise
                return None
    t=time.monotonic()
    with ThreadPoolExecutor(max_workers=100) as pool:winners=[x for x in pool.map(attempt,range(100)) if x]
    if len(winners)!=1:raise AssertionError(f'Reservas esperadas: 1; obtenidas: {len(winners)}')
    with app.app_context():
        assert c.Appointment.query.count()==1
        phone,code=winners[0];slot0=c.owned(phone,code).start_at
        for i in range(20):
            try:
                with patch('clinic._notify',side_effect=RuntimeError('Interrupción después del cambio de franja')):
                    c.reschedule(phone,code,pid,later)
                raise AssertionError('La inyección de fallo no ocurrió.')
            except RuntimeError:db.session.rollback()
            assert c.owned(phone,code).start_at==slot0
            offers=c.availability(sid,day,pid)
            assert any(x['start']==later for x in offers) and not any(x['start']==start for x in offers)
        print(json.dumps({'motor':version,'intentos_simultaneos':100,'confirmadas':len(winners),
                          'rollback_verificados':20,'tiempo_segundos':round(time.monotonic()-t,2)},ensure_ascii=False))
        db.session.remove();db.engine.dispose()


if __name__=='__main__':main()
