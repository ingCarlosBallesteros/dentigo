"""Ejecuta los tests de canal en una base temporal del MySQL privado ya iniciado."""
import json, os, secrets, sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pymysql
from runtime import ROOT, LOCAL, sock
from sqlalchemy.engine import URL

def main():
    keys=json.loads((LOCAL/'claves.json').read_text())
    name='dentigo_bt_'+secrets.token_hex(8)
    conn=pymysql.connect(unix_socket=sock(),user='root',password=keys['root'],autocommit=True)
    created=False
    try:
        with conn.cursor() as cur:
            cur.execute('CREATE DATABASE '+name+' CHARACTER SET utf8mb4')
            created=True
            cur.execute("GRANT ALL PRIVILEGES ON "+name+".* TO 'dentigo'@'localhost'")
        url=URL.create('mysql+pymysql',username='dentigo',password=keys['db'],host='localhost',database=name,
                       query={'charset':'utf8mb4','unix_socket':sock()})
        os.environ['DENTIGO_BOT_TEST_URL']=url.render_as_string(hide_password=False)
        suite=unittest.TestSuite(
            unittest.defaultTestLoader.discover(str(ROOT/'tests'),pattern=pattern)
            for pattern in ('test_bot.py','test_portal.py','test_dialogo_natural.py','test_pagos_paciente.py','test_cuenta_paciente.py','test_vinculos_paciente.py','test_directorio_chat.py')
        )
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    finally:
        if created:
            with conn.cursor() as cur:
                cur.execute("REVOKE ALL PRIVILEGES ON "+name+".* FROM 'dentigo'@'localhost'")
                cur.execute('DROP DATABASE '+name)
        conn.close()
if __name__=='__main__':sys.exit(main())
