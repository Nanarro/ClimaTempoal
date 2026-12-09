"""Interpretación Gemini para el monitor web.

La llave de Gemini vive solo en GitHub Actions. Este módulo genera
un JSON público con el texto ya interpretado para que GitHub Pages
nunca exponga la llave en el navegador.
"""

import json
import os
from datetime import datetime

from .clima import obtener_datos_climaticos, obtener_datos_ensemble
from .narrador import obtener_narrativa_dia
from .utils import logger, obtener_hora_mexico


def guardar_interpretacion_web(texto, base_dir=None, ahora=None,
                               weather_time=None):
    """Guarda el texto de Gemini en docs/data/interpretacion.json."""
    texto = (texto or "").strip()
    if not texto:
        return None

    ahora = ahora or obtener_hora_mexico()
    if isinstance(ahora, str):
        ahora = datetime.fromisoformat(ahora)

    base_dir = base_dir or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    carpeta = os.path.join(base_dir, "docs", "data")
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, "interpretacion.json")
    datos = {
        "text": texto,
        "generated_at": ahora.isoformat(),
        "weather_time": weather_time,
        "source": "Gemini",
    }
    ruta_temporal = ruta + ".tmp"
    with open(ruta_temporal, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=2)
        archivo.write("\n")
    os.replace(ruta_temporal, ruta)
    logger.info("🤖 Interpretación Gemini guardada para la web")
    return datos


def generar_interpretacion_web(base_dir=None):
    """Consulta Open-Meteo y Gemini; devuelve el JSON guardado o None."""
    datos = obtener_datos_climaticos(max_reintentos=3)
    if not datos:
        logger.warning("🤖 Interpretación web: sin datos de Open-Meteo")
        return None

    ensemble = None
    try:
        ensemble = obtener_datos_ensemble()
    except Exception as e:
        logger.warning(f"🤖 Interpretación web: sin ensemble ({e})")

    # Sin respaldo Groq: la web etiqueta este texto como Gemini y
    # debe ser realmente Gemini.
    texto = obtener_narrativa_dia(
        datos,
        ensemble=ensemble,
        permitir_respaldo_groq=False,
    )
    if not texto:
        logger.warning("🤖 Interpretación web: Gemini no devolvió texto; "
                       "se conserva la interpretación anterior")
        return None

    weather_time = (datos.get("current") or {}).get("time")
    return guardar_interpretacion_web(
        texto,
        base_dir=base_dir,
        weather_time=weather_time,
    )
