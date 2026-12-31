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


def huella_datos(datos):
    """Huella de lo que el texto afirma: máximas/mínimas/lluvia/
    viento de hoy y mañana. Si cambia materialmente (≥2° en una
    máxima, lluvia que aparece/desaparece, norte que entra), el
    texto guardado ya no describe los datos y se regenera aunque
    sea «reciente» (web 23 dic 2026: 32° sin lluvia de la 01:49
    contra tarjeta 27° con llovizna de las 06:01)."""
    daily = (datos or {}).get("daily") or {}
    partes = []
    for i in range(min(3, len(daily.get("time") or []))):
        def v(clave):
            arr = daily.get(clave) or []
            return arr[i] if i < len(arr) else None
        partes.append([
            daily["time"][i],
            round(v("temperature_2m_max") or 0),
            round(v("temperature_2m_min") or 0),
            round(v("precipitation_sum") or 0),
            round((v("precipitation_probability_max") or 0) / 20),
            round((v("wind_gusts_10m_max") or 0) / 15),
            v("weather_code"),
        ])
    return partes


def _huella_cambio_material(vieja, nueva):
    if not vieja or not nueva or len(vieja) != len(nueva):
        return True
    for a, b in zip(vieja, nueva):
        if a[0] != b[0]:
            return True
        if abs(a[1] - b[1]) >= 2 or abs(a[2] - b[2]) >= 2:
            return True
        if abs(a[3] - b[3]) >= 2 or abs(a[4] - b[4]) >= 2:
            return True
        if abs(a[5] - b[5]) >= 1:
            return True
        # El cielo también es afirmación del texto: despejado ->
        # nublado regenera aunque las temperaturas no se muevan.
        if len(a) > 6 and len(b) > 6 and a[6] != b[6]:
            return True
    return False


def guardar_interpretacion_web(texto, base_dir=None, ahora=None,
                               weather_time=None, huella=None,
                               auditoria=None):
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
        "huella_datos": huella,
        "source": "Gemini",
        # Auditoría de fase/corroboración: por qué el texto dice
        # la fase que dice (23 dic 2026 no se podía saber sin
        # reproducir en vivo; el campo que fallaba era
        # fenomenos.norte del parser SMN).
        "auditoria": auditoria,
    }
    ruta_temporal = ruta + ".tmp"
    with open(ruta_temporal, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=2)
        archivo.write("\n")
    os.replace(ruta_temporal, ruta)
    logger.info("🤖 Interpretación Gemini guardada para la web")
    return datos


EDAD_MINIMA_MINUTOS = 150


def interpretacion_reciente(base_dir=None, ahora=None,
                           edad_minima_minutos=EDAD_MINIMA_MINUTOS):
    """True si ya hay una interpretación de hace menos de 2.5 horas.

    GitHub retrasa o descarta corridas programadas con frecuencia
    (en diciembre de 2026 el cron de 3 horas corría cada 14-18 h),
    así que el workflow intenta cada 30 minutos y esta guarda evita
    regenerar y commitear de más: solo se genera cuando el texto
    guardado ya tiene 2.5 horas o más.
    """
    base_dir = base_dir or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    ruta = os.path.join(base_dir, "docs", "data",
                        "interpretacion.json")
    try:
        with open(ruta, encoding="utf-8") as archivo:
            datos = json.load(archivo)
        generado = datetime.fromisoformat(datos["generated_at"])
    except Exception:
        return False
    ahora = ahora or obtener_hora_mexico()
    if isinstance(ahora, str):
        ahora = datetime.fromisoformat(ahora)
    if generado.tzinfo is None and ahora.tzinfo is not None:
        generado = generado.replace(tzinfo=ahora.tzinfo)
    edad_minutos = (ahora - generado).total_seconds() / 60
    return 0 <= edad_minutos < edad_minima_minutos


def _leer_guardada(base_dir=None):
    base_dir = base_dir or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    ruta = os.path.join(base_dir, "docs", "data",
                        "interpretacion.json")
    try:
        with open(ruta, encoding="utf-8") as archivo:
            return json.load(archivo)
    except Exception:
        return None


def generar_interpretacion_web(base_dir=None, forzar=False):
    """Consulta Open-Meteo y Gemini; devuelve el JSON guardado o None.

    La guardada solo se conserva si es reciente Y sigue cuadrando
    con los datos actuales: huella sin cambio material y texto que
    pasa la compuerta contra hoy. En evento de frente (fase
    futura/en_curso) la edad máxima baja a 60 minutos."""
    datos = obtener_datos_climaticos(max_reintentos=3)
    if not datos:
        logger.warning("🤖 Interpretación web: sin datos de Open-Meteo")
        return None
    corroboracion = None
    try:
        from .vigilancia import corroborar_con_smn
        corroboracion = corroborar_con_smn()
    except Exception:
        pass
    if not forzar:
        guardada = _leer_guardada(base_dir)
        edad_max = EDAD_MINIMA_MINUTOS
        try:
            from .narrador import determinar_fase_frente
            if determinar_fase_frente(datos, corroboracion).get("fase") in (
                    "futura", "en_curso"):
                edad_max = 60
        except Exception:
            pass
        if guardada and interpretacion_reciente(
                base_dir=base_dir, edad_minima_minutos=edad_max):
            if _huella_cambio_material(
                    guardada.get("huella_datos"), huella_datos(datos)):
                logger.info("🤖 Interpretación web: los datos "
                            "cambiaron; se regenera aunque sea "
                            "reciente")
            else:
                # Re-comprobar el texto guardado contra datos de hoy
                try:
                    from .narrador import determinar_fase_frente
                    from .verificacion import (contexto_desde_datos,
                                               verificar_texto)
                    ctx = contexto_desde_datos(
                        datos=datos, corroboracion=corroboracion,
                        fase_info=determinar_fase_frente(datos, corroboracion),
                        rels_default=[0, 1])
                    motivos = verificar_texto(
                        guardada.get("text") or "", ctx)
                except Exception:
                    motivos = []
                if not motivos:
                    logger.info("🤖 Interpretación web: la guardada "
                                "es reciente y cuadra; no se "
                                "regenera")
                    return None
                logger.info("🤖 Interpretación web: la guardada ya "
                            f"no cuadra ({motivos[0]}); se regenera")

    ensemble = None
    try:
        ensemble = obtener_datos_ensemble()
    except Exception as e:
        logger.warning(f"🤖 Interpretación web: sin ensemble ({e})")

    # Gemini interpreta y Groq respalda si Gemini mete tecnicismos
    # o falla; la web ya no etiqueta quién lo escribió.
    texto = obtener_narrativa_dia(
        datos,
        ensemble=ensemble,
        corroboracion=corroboracion,
    )
    if not texto:
        logger.warning("🤖 Interpretación web: Gemini no devolvió texto; "
                       "se conserva la interpretación anterior")
        return None

    weather_time = (datos.get("current") or {}).get("time")
    auditoria = None
    try:
        from .narrador import determinar_fase_frente
        info = determinar_fase_frente(datos, corroboracion)
        corr = corroboracion or {}
        auditoria = {
            "fase": info.get("fase"),
            "viento_fuerte_hoy": info.get("viento_fuerte_hoy"),
            "rafaga_hoy": info.get("rafaga_hoy"),
            "smn_region_hoy": info.get("smn_region_hoy"),
            "smn_desde": info.get("smn_desde"),
            "tmax_hoy": info.get("tmax_hoy"),
            "tmax_cambio": info.get("tmax_cambio"),
            "smn_frente": corr.get("frente_numero"),
            "smn_aviso": corr.get("numero_aviso"),
            "smn_fecha_aviso": corr.get("fecha_aviso_iso")
            or corr.get("fecha_aviso"),
            "smn_veracruz": corr.get("menciona_veracruz"),
            "smn_tamaulipas": corr.get("menciona_tamaulipas"),
            "smn_fenomeno_norte": bool(
                (corr.get("fenomenos") or {}).get("norte")),
        }
        logger.info(f"🤖 Interpretación web auditoría: {auditoria}")
    except Exception:
        pass
    return guardar_interpretacion_web(
        texto,
        base_dir=base_dir,
        weather_time=weather_time,
        huella=huella_datos(datos),
        auditoria=auditoria,
    )
