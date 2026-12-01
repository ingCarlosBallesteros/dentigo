#!/bin/zsh
cd "${0:A:h}"
if [[ -r .local/primer-acceso.txt ]]; then
  echo "Datos del primer inicio. Si la contraseña se cambió después, usa la nueva."
  cat .local/primer-acceso.txt
else
  echo "Inicia DentiGO por primera vez, o usa la contraseña que configuraste."
fi
echo
read '?Pulsa Intro para cerrar.'
