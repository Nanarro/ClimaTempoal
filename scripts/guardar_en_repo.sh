#!/bin/sh
# Empuja el commit de estado ya creado a main, reintentando.
# Si otro workflow commiteó mientras tanto, rebasea; si el rebase
# choca en archivos de estado conocidos, los fusiona por
# significado (scripts/fusionar_estado.py) en vez de abortar y
# repetir el mismo choque. Sin esto, un rechazo al guardar perdía
# el anti-spam y la siguiente corrida duplicaba el aviso
# (fallo del 30 dic 2026, 19:00).
set -u
for intento in 1 2 3 4 5; do
  if git push origin HEAD:main; then
    exit 0
  fi
  echo "Guardar en el repo fallo (intento $intento/5), reintentando..."
  git fetch origin main || true
  if ! git rebase origin/main; then
    if python3 scripts/fusionar_estado.py; then
      GIT_EDITOR=true git rebase --continue || {
        git rebase --abort 2>/dev/null || true
      }
    else
      git rebase --abort 2>/dev/null || true
    fi
  fi
  sleep $((intento * 5))
done
echo "::error::No se pudo guardar el estado en el repo tras 5 intentos; la siguiente corrida podria duplicar la publicacion"
exit 1
