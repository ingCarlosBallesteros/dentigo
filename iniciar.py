#!/usr/bin/env python3
"""Punto de entrada sin dependencias. Prepara un entorno privado y lanza el consultorio."""
import os,subprocess,sys,venv
from pathlib import Path
root=Path(__file__).resolve().parent
def main():
    if sys.version_info<(3,11):sys.exit("DentiGO requiere Python 3.11+ (las dependencias sin conexión son para Python 3.13 en macOS arm64).")
    py=root/".venv/bin/python"
    if not py.exists():
        print("Creando el entorno privado de Python…",flush=True)
        venv.EnvBuilder(with_pip=True).create(py.parent.parent)
    marker=py.parent.parent/".dentigo-deps-v1"
    if not marker.exists():
        cmd=[str(py),"-m","pip","install","--disable-pip-version-check"]
        run=subprocess.run(cmd+["--no-index","--find-links",str(root/"vendor/wheels"),"-r",str(root/"requirements.lock")])
        if run.returncode:subprocess.run(cmd+["-r",str(root/"requirements.txt")],check=True)
        marker.touch()
    os.chdir(root)
    os.execv(py,[str(py),str(root/"serve.py"),*sys.argv[1:]])
if __name__=="__main__":main()
