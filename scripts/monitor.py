#!/usr/bin/env python3
"""Sonda externa. No lee mensajes, agendas ni credenciales. Ctrl+C para salir."""
import argparse,datetime,json,os,pathlib,sqlite3,time,urllib.request
p=argparse.ArgumentParser()
p.add_argument("--url",default="http://127.0.0.1:8765/healthz");p.add_argument("--informe",action="store_true");p.add_argument("--una-vez",action="store_true")
args=p.parse_args()
file=pathlib.Path(__file__).resolve().parents[1]/".local"/"monitor.sqlite"
file.parent.mkdir(exist_ok=True,mode=0o700)
# Almacén independiente del motor observado: puede registrar caídas de MySQL.
cn=sqlite3.connect(file);cn.execute("CREATE TABLE IF NOT EXISTS muestras (minuto INTEGER PRIMARY KEY, ok INTEGER NOT NULL)")
if args.informe:
    now=int(time.time()//60);expected=30*24*60
    first=cn.execute("SELECT min(minuto) FROM muestras").fetchone()[0]
    n,ok=cn.execute("SELECT count(*),coalesce(sum(ok),0) FROM muestras WHERE minuto>? AND minuto<=?",(now-expected,now)).fetchone()
    print(json.dumps({"ventana_dias":30,"muestras":n,"minutos_sin_muestra":expected-n,"disponibilidad_minima_pct":round(100*ok/expected,3),"ventana_transcurrida":first is not None and now-first>=expected-1},ensure_ascii=False,indent=2))
else:
    while True:
        now=int(time.time()//60)
        try:
            with urllib.request.urlopen(args.url,timeout=6) as r:ok=int(r.status==200 and json.load(r).get('status')=='ok')
        except Exception:ok=0
        cn.execute("INSERT OR IGNORE INTO muestras VALUES (?,?)",(now,ok));cn.commit()
        if args.una_vez:break
        time.sleep(max(.1,(now+1)*60-time.time()))
