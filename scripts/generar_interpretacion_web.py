#!/usr/bin/env python3
"""Genera la interpretación Gemini que consume la web.

Se ejecuta en GitHub Actions, donde GEMINI_API_KEY está guardada
como secreto. No envía nada a Telegram.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.interpretacion_web import generar_interpretacion_web


if __name__ == "__main__":
    forzar = "--forzar" in sys.argv
    resultado = generar_interpretacion_web(forzar=forzar)
    if resultado:
        print("Interpretación Gemini actualizada para la web.")
    else:
        print("No se actualizó la interpretación; se conserva la anterior.")
