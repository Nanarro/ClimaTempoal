#!/bin/sh
# ClimaTempoal — instalador de un solo comando (Linux, macOS, Termux y a-Shell en iOS/iPadOS)
#
#   curl -fsSL https://nanarro.github.io/ClimaTempoal/instalar.sh | sh
#
# Desinstalar:
#   curl -fsSL https://nanarro.github.io/ClimaTempoal/instalar.sh | sh -s -- --desinstalar
#
# No usa sudo: todo queda en tu carpeta personal.
# Opción avanzada: CLIMATEMPOAL_URL cambia de dónde se baja la app
# (sirve para probar con file:// o un servidor local).
set -eu

URL="${CLIMATEMPOAL_URL:-https://nanarro.github.io/ClimaTempoal/climatempoal.py}"
ACCION="${1:-instalar}"

# ¿Dónde va el comando? Termux tiene su propia carpeta ($PREFIX/bin,
# que ya está en el PATH). En Linux/macOS va a ~/.local/bin.
ES_TERMUX=0
case "${PREFIX:-}" in
  *com.termux*) ES_TERMUX=1 ;;
esac
# a-Shell (iOS/iPadOS): $HOME es de solo lectura y los comandos del
# usuario viven en ~/Documents/bin, que ya está en el PATH. Python y
# curl ya vienen incluidos en la app.
ES_ASHELL=0
if [ "${TERM_PROGRAM:-}" = "a-Shell" ]; then
  ES_ASHELL=1
elif [ -d "$HOME/Documents" ] && [ ! -w "$HOME" ]; then
  ES_ASHELL=1
fi
if [ "$ES_TERMUX" = 1 ]; then
  BIN="$PREFIX/bin"
elif [ "$ES_ASHELL" = 1 ]; then
  BIN="$HOME/Documents/bin"
else
  BIN="$HOME/.local/bin"
fi
DESTINO="$BIN/climatempoal"
MARCA="# ClimaTempoal: comando en ~/.local/bin"

decir() { printf '%s\n' "$*"; }

if [ "$ACCION" = "--desinstalar" ]; then
  if [ -f "$DESTINO" ]; then
    rm -f "$DESTINO"
    decir "Listo: ClimaTempoal se quitó de $BIN."
  else
    decir "ClimaTempoal no estaba instalado en $BIN; nada que quitar."
  fi
  if [ "$ES_TERMUX" = 0 ] && [ "$ES_ASHELL" = 0 ]; then
    decir "Si quieres, borra también la línea de ClimaTempoal en tu .bashrc o .zshrc."
  fi
  exit 0
fi

decir "Instalando ClimaTempoal en tu terminal..."

# 1) Python: la app solo necesita Python 3, nada más.
if ! command -v python3 >/dev/null 2>&1; then
  if [ "$ES_TERMUX" = 1 ]; then
    decir "Falta Python; lo instalo con pkg (sin sudo, como todo en Termux)..."
    pkg install -y python
  elif [ "$(uname -s)" = "Darwin" ]; then
    if command -v brew >/dev/null 2>&1; then
      decir "Falta Python; lo instalo con Homebrew..."
      brew install python
    else
      decir "Falta Python 3. Instálalo desde https://www.python.org/downloads/ y vuelve a correr este comando."
      exit 1
    fi
  else
    decir "Falta Python 3. Instálalo con el comando de tu distro y vuelve a correr este instalador:"
    if command -v apt >/dev/null 2>&1; then
      decir "  sudo apt install python3"
    elif command -v dnf >/dev/null 2>&1; then
      decir "  sudo dnf install python3"
    elif command -v pacman >/dev/null 2>&1; then
      decir "  sudo pacman -S python"
    elif command -v apk >/dev/null 2>&1; then
      decir "  sudo apk add python3"
    elif command -v zypper >/dev/null 2>&1; then
      decir "  sudo zypper install python3"
    else
      decir "  (busca python3 en tu gestor de paquetes)"
    fi
    exit 1
  fi
fi

# 2) Bajar la app.
mkdir -p "$BIN"
TMP="$DESTINO.tmp.$$"
trap 'rm -f "$TMP"' EXIT INT TERM
if command -v curl >/dev/null 2>&1; then
  curl -fsSL "$URL" -o "$TMP"
elif command -v wget >/dev/null 2>&1; then
  wget -qO "$TMP" "$URL"
else
  decir "No encontré curl ni wget para bajar la app."
  if [ "$ES_TERMUX" = 1 ]; then
    decir "Instala curl con: pkg install curl"
  fi
  exit 1
fi
# Que lo bajado sea de verdad la app y no una página de error.
if ! grep -q "ClimaTempoal" "$TMP"; then
  decir "Lo que se bajó no parece ClimaTempoal; no instalé nada."
  exit 1
fi
chmod +x "$TMP"
mv "$TMP" "$DESTINO"
trap - EXIT INT TERM

# 3) Que la terminal encuentre el comando: ~/.local/bin en el PATH,
# solo si hace falta y sin duplicar la línea.
case ":$PATH:" in
  *":$BIN:"*) EN_PATH=1 ;;
  *) EN_PATH=0 ;;
esac
if [ "$EN_PATH" = 0 ] && [ "$ES_TERMUX" = 0 ] && [ "$ES_ASHELL" = 0 ]; then
  case "${SHELL:-}" in
    */zsh) RC="$HOME/.zshrc" ;;
    *) RC="$HOME/.bashrc" ;;
  esac
  touch "$RC"
  if ! grep -qF "$MARCA" "$RC"; then
    {
      printf '\n%s\n' "$MARCA"
      printf 'export PATH="$HOME/.local/bin:$PATH"\n'
    } >> "$RC"
    decir "Añadí ~/.local/bin a tu PATH en $RC (una sola vez)."
  fi
  decir "Cierra y abre la terminal, o corre: export PATH=\"\$HOME/.local/bin:\$PATH\""
fi

# 4) Verificación final.
if python3 "$DESTINO" --version >/dev/null 2>&1; then
  decir "Listo: $(python3 "$DESTINO" --version) quedó instalado."
  decir "Úsalo escribiendo: climatempoal"
else
  decir "Algo falló al verificar la instalación."
  exit 1
fi
