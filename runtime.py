"""Motor privado MySQL sin privilegios de sistema, sin TCP ni acceso a otras bases."""
import base64,contextlib,hashlib,json,os,platform,secrets,shutil,subprocess,sys,tarfile,tempfile,time
from pathlib import Path
from urllib.parse import quote
ROOT=Path(__file__).resolve().parent
LOCAL=Path(os.getenv("DENTIGO_HOME",ROOT/".local")).resolve()
DIST="mysql-8.4.11-macos15-arm64"
def private_write(path,data):
    path=Path(path)
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False,encoding="utf8") as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    os.chmod(f.name,0o600);os.replace(f.name,path)
def load_keys():
    LOCAL.mkdir(parents=True,exist_ok=True,mode=0o700);os.chmod(LOCAL,0o700)
    f=LOCAL/"claves.json"
    if not f.exists():
        if (LOCAL/"datos").exists():raise RuntimeError("Falta claves.json: restaura las claves originales antes de abrir los datos.")
        private_write(f,json.dumps({**{k:secrets.token_hex(32) for k in ("root","db","session","index")},**{k:base64.urlsafe_b64encode(os.urandom(32)).decode() for k in ("data","backup")}}))
    return json.loads(f.read_text())
def binaries():
    target=LOCAL/DIST
    if (target/"bin/mysqld").is_file():return target
    archive=ROOT/"vendor"/(DIST+".tar.gz")
    if platform.system()!="Darwin" or platform.machine()!="arm64" or not archive.exists():raise RuntimeError("Usa un MySQL externo con DATABASE_URL en .env o ejecuta el paquete completo en un Mac Apple Silicon.")
    print("Preparando MySQL 8.4 privado (solo la primera vez)…",flush=True)
    with archive.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!="b96e00493bc3499b9ffd7f08d65c5d64933af0383a8287d9873b64f94c2d6009": raise RuntimeError("El paquete MySQL no pasó la verificación.")
    with tempfile.TemporaryDirectory(dir=LOCAL) as td:
        with tarfile.open(archive) as t:t.extractall(td,filter="data")
        Path(td,DIST).rename(target)
    return target
def sock():return str(LOCAL/"mysql.sock")
def env_defaults(keys):
    os.environ.setdefault("SECRET_KEY",keys["session"])
    os.environ.setdefault("INDEX_KEY",keys["index"])
    os.environ.setdefault("DATA_KEY",keys["data"])
    os.environ.setdefault("DATABASE_URL","mysql+pymysql://dentigo:"+keys["db"]+"@localhost/dentigo?charset=utf8mb4&unix_socket="+quote(sock(),safe=""))
@contextlib.contextmanager
def mysql_server(keys):
    import pymysql
    base=binaries();data=LOCAL/"datos";err=LOCAL/"mysql.log"
    fresh=not data.exists()
    prefix=[str(base/"bin/mysqld"),"--no-defaults","--basedir="+str(base),"--datadir="+str(data),"--log-error="+str(err)]
    if fresh:
        init=LOCAL/"inicializando";init.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=init) as tmp:
            args=[str(base/"bin/mysqld"),"--no-defaults","--initialize-insecure","--basedir="+str(base),"--datadir="+tmp,"--log-error="+str(err)]
            subprocess.run(args,check=True);Path(tmp).rename(data)
    initfile=LOCAL/"mysql-inicial.sql"
    # Idempotente incluso si se interrumpió el primer arranque. Solo en instancia privada.
    private_write(initfile,"ALTER USER 'root'@'localhost' IDENTIFIED BY '"+keys["root"]+"';\nCREATE DATABASE IF NOT EXISTS dentigo CHARACTER SET utf8mb4;\nCREATE USER IF NOT EXISTS 'dentigo'@'localhost' IDENTIFIED BY '"+keys["db"]+"';\nGRANT ALL PRIVILEGES ON dentigo.* TO 'dentigo'@'localhost';\n")
    proc=subprocess.Popen(prefix+["--skip-networking","--mysqlx=0","--socket="+sock(),"--pid-file="+str(LOCAL/"mysql.pid"),"--init-file="+str(initfile),"--skip-log-bin","--innodb-buffer-pool-size=96M","--secure-file-priv=NULL","--local-infile=OFF"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(240):
            if proc.poll() is not None:raise RuntimeError("MySQL no inició. Consulta "+str(err))
            try:
                conn=pymysql.connect(unix_socket=sock(),user="dentigo",password=keys["db"],database="dentigo",connect_timeout=1);conn.close();break
            except pymysql.MySQLError:time.sleep(.25)
        else:raise RuntimeError("Tiempo de espera agotado al iniciar MySQL.")
        initfile.unlink(missing_ok=True)
        yield
    finally:
        initfile.unlink(missing_ok=True)
        if proc.poll() is None:
            proc.terminate();proc.wait(timeout=60)
