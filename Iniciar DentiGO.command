#!/bin/zsh
cd "${0:A:h}"
py=/Library/Frameworks/Python.framework/Versions/3.13/bin/python3
[[ -x "$py" ]] || py=python3
"$py" iniciar.py
rc=$?
if (( rc != 0 )); then echo "No fue posible iniciar DentiGO. Pulsa Intro para cerrar."; read; fi
exit $rc
