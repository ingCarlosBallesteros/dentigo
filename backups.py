"""Copias consistentes de la instancia privada, cifradas y autenticadas."""
import contextlib,os,re,secrets,subprocess,tempfile,time
from datetime import datetime,timezone
from pathlib import Path
from cryptography.fernet import Fernet
from runtime import LOCAL,binaries,load_keys,sock

@contextlib.contextmanager
def options(keys,root=False):
    with tempfile.NamedTemporaryFile(mode="w",dir=LOCAL,suffix=".cnf") as f:
        f.write("[client]\nuser="+("root" if root else "dentigo")+"\npassword="+keys["root" if root else "db"]+"\nsocket="+sock()+"\n")
        f.flush();yield "--defaults-file="+f.name

def backup():
    keys=load_keys();folder=LOCAL/"respaldos";folder.mkdir(exist_ok=True,mode=0o700)
    with options(keys) as login:
        raw=subprocess.check_output([str(binaries()/"bin/mysqldump"),login,"--no-tablespaces","--set-gtid-purged=OFF","--single-transaction","--skip-lock-tables","--quick","--hex-blob","dentigo"],timeout=300)
    name=datetime.now(timezone.utc).strftime("dentigo-%Y%m%dT%H%M%S%fZ.sql.enc")
    path=folder/name
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:f.write(Fernet(keys["backup"]).encrypt(raw))
    os.replace(f.name,path)
    return path
def daily_backup():
    folder=LOCAL/"respaldos"
    copies=sorted(folder.glob("dentigo-*.sql.enc"))
    if not copies or time.time()-copies[-1].stat().st_mtime>=23.5*3600:return backup()

def restore_copy(file):
    """Restaura únicamente en un esquema NUEVO, nunca reemplaza el original."""
    import pymysql
    keys=load_keys()
    data=Fernet(keys["backup"]).decrypt(Path(file).read_bytes())
    schema="dentigo_recuperado_"+secrets.token_hex(6)
    conn=pymysql.connect(unix_socket=sock(),user="root",password=keys["root"],autocommit=True)
    try:
        with conn.cursor() as c:c.execute(f"CREATE DATABASE {schema} CHARACTER SET utf8mb4")
        with options(keys,root=True) as login:
            subprocess.run([str(binaries()/"bin/mysql"),login,"--binary-mode",schema],input=data,check=True,timeout=300)
        with conn.cursor() as c:
            c.execute(f"SELECT COUNT(*) FROM {schema}.staff_users")
            if c.fetchone()[0]<1:raise RuntimeError("La copia no contiene personal autorizado.")
    finally:conn.close()
    return schema
