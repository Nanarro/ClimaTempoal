"""
Vigilancia autónoma de eventos que necesitan atención en Tempoal.

Corre en GitHub Actions (workflow alertas.yml) sin depender de nadie:
revisa las próximas 48 horas y, si detecta un evento importante que no
se ha avisado, manda un aviso urgente a Telegram y deja la alerta
publicada en docs/data/alerta-actual.json para la página web.

Eventos cubiertos: frente frío / norte, viento fuerte, lluvia fuerte
o importante (incluida la que amanece), tormenta, granizo, niebla
densa, frío fuerte, calor extremo/golpe de calor, UV extremo, río
Tempoal crecido / riesgo de inundación (GloFAS + lluvia acumulada)
y cambios bruscos del
pronóstico frente a la revisión anterior.

Anti-spam: el estado vive en docs/data/alertas-estado.json (se commitea
solo cuando cambia). Cada evento se avisa una vez por día y tipo; se
re-avisa solo si la severidad sube.
"""

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from .utils import logger

LAT = 21.5189
LON = -98.3867
TZ = ZoneInfo("America/Mexico_City")
URL_API = "https://api.open-meteo.com/v1/forecast"
URL_RIO = "https://flood-api.open-meteo.com/v1/flood"
# Celda GloFAS del cauce principal del río Tempoal (cuenca Pánuco),
# al oeste del pueblo; la celda del pueblo es un arroyo menor.
RIO_LAT, RIO_LON = 21.5, -98.45
# Percentiles históricos 2015-2025 de esa celda (m3/s): p50=45,
# p90=205, p95=300, p98=457, p99=658, máximo ~1287.
RIO_UMBRAL_ATENCION = 300    # ~p95: río muy crecido
RIO_UMBRAL_IMPORTANTE = 450  # ~p98: riesgo de desbordamiento
RIO_UMBRAL_SEVERO = 650      # ~p99: avenida mayor
NOMBRES_SEVERIDAD = {1: "ATENCIÓN", 2: "IMPORTANTE", 3: "SEVERO"}


def obtener_datos_alerta(max_reintentos=3, timeout=20):
    params = {
        "latitude": LAT,
        "longitude": LON,
        "hourly": [
            "temperature_2m", "apparent_temperature",
            "precipitation_probability", "precipitation", "weather_code",
            "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m",
            "surface_pressure", "visibility", "uv_index",
        ],
        "daily": [
            "weather_code", "temperature_2m_max", "temperature_2m_min",
            "apparent_temperature_max", "apparent_temperature_min",
            "uv_index_max", "precipitation_sum",
            "precipitation_probability_max", "wind_speed_10m_max",
            "wind_gusts_10m_max", "wind_direction_10m_dominant",
        ],
        "timezone": "America/Mexico_City",
        "past_days": 1,
        "forecast_days": 3,
    }
    for intento in range(1, max_reintentos + 1):
        try:
            r = requests.get(URL_API, params=params, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            logger.warning(f"Alertas: intento {intento} falló: {e}")
    return None


def _es_norte(grados):
    return grados is not None and (grados >= 315 or grados <= 45)


def _horas(datos, desde, hasta):
    out = []
    for i, t in enumerate(datos["hourly"]["time"]):
        dt = datetime.fromisoformat(t).replace(tzinfo=TZ)
        if desde <= dt < hasta:
            out.append(i)
    return out


def _maximo(valores, indices):
    vals = [valores[i] for i in indices if valores[i] is not None]
    return max(vals) if vals else None


def _minimo(valores, indices):
    vals = [valores[i] for i in indices if valores[i] is not None]
    return min(vals) if vals else None


def _suma(valores, indices):
    return sum(valores[i] or 0 for i in indices)


def detectar_eventos(datos, ahora=None, snapshot_previo=None):
    ahora = ahora or datetime.now(TZ)
    h = datos["hourly"]
    d = datos["daily"]
    eventos = []

    def agregar(tipo, fecha, severidad, titulo, detalle, preparar):
        eventos.append({
            "id": f"{tipo}:{fecha}", "tipo": tipo, "fecha": fecha,
            "severidad": severidad, "titulo": titulo,
            "detalle": detalle, "preparar": preparar,
        })

    for idx in (1, 2):
        if idx >= len(d["time"]):
            continue
        fecha = d["time"][idx]
        dia = datetime.fromisoformat(fecha).replace(tzinfo=TZ)
        if dia + timedelta(days=1) <= ahora:
            continue
        etiqueta = "hoy" if idx == 1 else "mañana"
        tmax = d["temperature_2m_max"][idx]
        tmin = d["temperature_2m_min"][idx]
        sens_max = d["apparent_temperature_max"][idx]
        sens_min = d["apparent_temperature_min"][idx]
        lluvia_mm = d["precipitation_sum"][idx] or 0
        lluvia_prob = d["precipitation_probability_max"][idx] or 0
        rafagas = d["wind_gusts_10m_max"][idx] or 0
        viento = d["wind_speed_10m_max"][idx] or 0
        dir_dom = d["wind_direction_10m_dominant"][idx]
        codigo = d["weather_code"][idx]
        uv = d["uv_index_max"][idx] or 0
        tmax_prev = d["temperature_2m_max"][idx - 1]
        caida = (tmax_prev - tmax) if tmax_prev is not None and tmax is not None else 0

        idx_dia = _horas(datos, dia, dia + timedelta(days=1))
        idx_madrugada = _horas(datos, dia, dia + timedelta(hours=10))
        lluvia_manana_mm = _suma(h["precipitation"], idx_madrugada)
        prob_manana = _maximo(h["precipitation_probability"], idx_madrugada) or 0
        rafagas_norte = _maximo(
            h["wind_gusts_10m"],
            [i for i in idx_dia if _es_norte(h["wind_direction_10m"][i])],
        ) or 0
        lluvia_hora_max = _maximo(h["precipitation"], idx_dia) or 0
        visibilidad_min = _minimo(h["visibility"], idx_madrugada)
        codigos_dia = {h["weather_code"][i] for i in idx_dia}

        # Frente frío = caída CON lluvia o norte fuerte ese día.
        # La caída seca del día siguiente es el aire frío residual,
        # no otro frente (corrección de Genaro, 2026-12-14).
        if caida >= 5 and (
            rafagas_norte >= 35
            or (lluvia_prob >= 50 and lluvia_mm >= 3)
            or (caida >= 8 and _es_norte(dir_dom))
        ):
            sev = 3 if (caida >= 8 or rafagas_norte >= 60) else 2
            agregar(
                "frente_frio", fecha, sev,
                f"Frente frío {etiqueta} en Tempoal",
                f"La temperatura máxima cae de {tmax_prev:.0f}° a {tmax:.0f}° "
                f"(mínima {tmin:.0f}°), con viento fuerte del norte.",
                "Chamarra gruesa desde temprano y asegurar cosas sueltas.",
            )
        elif rafagas_norte >= 45:
            agregar(
                "norte", fecha, 3 if rafagas_norte >= 65 else 2,
                f"Norte fuerte {etiqueta} en Tempoal",
                "Viento del norte muy fuerte, de los que tumban cosas sueltas.",
                "Asegurar láminas y objetos sueltos; cuidado al manejar.",
            )

        if rafagas >= 55 or viento >= 38:
            agregar(
                "viento_fuerte", fecha, 3 if rafagas >= 75 else 2,
                f"Viento muy fuerte {etiqueta} en Tempoal",
"Viento muy fuerte todo el día, con ráfagas peligrosas.",
                "Asegurar objetos sueltos y alejarse de árboles y anuncios.",
            )

        if codigos_dia & {96, 99}:
            agregar(
                "granizo", fecha, 3,
                f"Tormenta con posible granizo {etiqueta} en Tempoal",
                "El pronóstico marca tormenta con granizo.",
                "Resguardar vehículos y no salir durante la tormenta.",
            )
        elif codigo in (95, 96, 99) or 95 in codigos_dia:
            agregar(
                "tormenta", fecha, 2,
                f"Tormenta eléctrica {etiqueta} en Tempoal",
                f"Tormenta con probabilidad de lluvia de {lluvia_prob:.0f}% "
                f"y unos {lluvia_mm:.0f} mm esperados.",
                "Evitar estar a la intemperie cuando truene; desconectar "
                "aparatos sensibles.",
            )

        if lluvia_mm >= 25 or lluvia_hora_max >= 10:
            agregar(
                "lluvia_fuerte", fecha, 3,
                f"Lluvia fuerte {etiqueta} en Tempoal",
                f"Se esperan unos {lluvia_mm:.0f} mm en el día, con ratos "
                f"de hasta {lluvia_hora_max:.0f} mm por hora.",
                "Paraguas e impermeable; cuidado con encharcamientos y "
                "calles que se inundan.",
            )
        elif lluvia_mm >= 8 and lluvia_prob >= 80 or lluvia_mm >= 10 and lluvia_prob >= 70:
            agregar(
                "lluvia_importante", fecha, 2,
                f"Lluvia importante {etiqueta} en Tempoal",
                f"Probabilidad de {lluvia_prob:.0f}% con unos "
                f"{lluvia_mm:.0f} mm esperados.",
                "Salir con paraguas y tiempo extra.",
            )
        elif idx == 2 and prob_manana >= 70 and lluvia_manana_mm >= 3:
            agregar(
                "lluvia_amanece", fecha, 1,
                "Mañana amanece lloviendo en Tempoal",
                f"En la madrugada y mañana la probabilidad de lluvia es "
                f"de {prob_manana:.0f}% (unos {lluvia_manana_mm:.0f} mm "
                f"antes de las 10 a.m.).",
                "Dejar el paraguas listo desde esta noche.",
            )

        if codigos_dia & {71, 73, 75, 77, 85, 86}:
            agregar(
                "nieve_sospechosa", fecha, 1,
                f"El modelo marca nieve {etiqueta} en Tempoal (sospechoso)",
                "Con un frente frío el modelo a veces marca nieve por el "
                "aire frío en altura, aunque en el suelo no llegue a nevar. "
                f"La mínima esperada es de {tmin:.0f}°.",
                "No alarmarse todavía: revisar la lectura de la IA en este "
                "aviso y abrigarse por el frío, que ese sí es seguro.",
            )

        if (codigos_dia & {45, 48}) and (
            visibilidad_min is None or visibilidad_min < 1000
        ):
            agregar(
                "niebla", fecha, 1,
                f"Niebla densa {etiqueta} temprano en Tempoal",
                "Visibilidad muy baja en la madrugada y primeras horas.",
                "Manejar despacio y con luces encendidas.",
            )

        if tmin is not None and (tmin <= 12 or (sens_min is not None and sens_min <= 10)):
            sev = 2 if (tmin <= 8 or (sens_min is not None and sens_min <= 6)) else 1
            agregar(
                "frio", fecha, sev,
                f"Frío fuerte {etiqueta} en Tempoal",
                f"Mínima de {tmin:.0f}°"
                + (f", sensación de {sens_min:.0f}°" if sens_min is not None else "")
                + f"; máxima de solo {tmax:.0f}°.",
                "Chamarra gruesa, sobre todo temprano y en la noche; "
                "cuidar a niños y adultos mayores.",
            )

        if (tmax is not None and tmax >= 38) or (sens_max is not None and sens_max >= 42):
            sev_calor = 3 if ((tmax or 0) >= 40 or (sens_max or 0) >= 45) else 2
            agregar(
                "calor_extremo", fecha, sev_calor,
                f"Calor extremo {etiqueta} en Tempoal",
                f"Máxima de {tmax:.0f}°"
                + (f", sensación de {sens_max:.0f}°" if sens_max is not None else "")
                + ".",
                "Riesgo de golpe de calor: agua a la mano, sombra, ropa "
                "ligera y evitar esfuerzo y sol directo al mediodía; "
                "cuidar a niños y adultos mayores.",
            )
        elif uv >= 11:
            agregar(
                "uv_extremo", fecha, 1,
                f"Sol muy fuerte {etiqueta} en Tempoal",
                f"Índice UV máximo de {uv:.0f} (extremo).",
                "Protector solar, gorra y sombra entre 11 a.m. y 4 p.m.",
            )

    if snapshot_previo and len(d["time"]) > 2:
        fecha_manana = d["time"][2]
        prev = snapshot_previo.get(fecha_manana)
        if prev:
            prob_antes = prev.get("lluvia_prob") or 0
            prob_ahora = d["precipitation_probability_max"][2] or 0
            tmax_antes = prev.get("tmax")
            tmax_ahora = d["temperature_2m_max"][2]
            if prob_antes < 30 and prob_ahora >= 70:
                agregar(
                    "cambio_brusco_lluvia", fecha_manana, 2,
                    "El pronóstico cambió: mañana ahora sí llueve",
                    f"Ayer la probabilidad de lluvia para mañana era de "
                    f"{prob_antes:.0f}% y ahora subió a {prob_ahora:.0f}%.",
                    "Paraguas listo desde esta noche.",
                )
            if (
                tmax_antes is not None and tmax_ahora is not None
                and tmax_antes - tmax_ahora >= 6
            ):
                agregar(
                    "cambio_brusco_frio", fecha_manana, 2,
                    "El pronóstico cambió: mañana mucho más frío",
                    f"Ayer se esperaba máxima de {tmax_antes:.0f}° para "
                    f"mañana y ahora bajó a {tmax_ahora:.0f}°.",
                    "Chamarra lista desde esta noche.",
                )

    por_id = {}
    for ev in eventos:
        if ev["id"] not in por_id or ev["severidad"] > por_id[ev["id"]]["severidad"]:
            por_id[ev["id"]] = ev
    return sorted(por_id.values(), key=lambda e: (-e["severidad"], e["fecha"]))


def obtener_datos_rio(max_reintentos=3, timeout=20):
    """Caudal diario del río Tempoal (GloFAS, Open-Meteo Flood)."""
    params = {"latitude": RIO_LAT, "longitude": RIO_LON,
              "daily": "river_discharge", "past_days": 7,
              "forecast_days": 7}
    for intento in range(1, max_reintentos + 1):
        try:
            r = requests.get(URL_RIO, params=params, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            logger.warning(f"Río: intento {intento} falló: {e}")
    return None


def detectar_rio(datos_rio, datos=None, ahora=None):
    """
    Río Tempoal crecido / inundación. El río responde lento: la
    avenida tarda ~20 h en bajar, así que se vigila hoy y los
    próximos días, no solo el momento de la lluvia. Umbrales por
    percentiles históricos de la celda GloFAS; lluvia acumulada de
    3 días como factor pluvial. Texto público en palabras; el dato
    técnico (m3/s) va solo en el detalle interno/ejecutivo.
    """
    if not datos_rio:
        return []
    ahora = ahora or datetime.now(TZ)
    d = datos_rio.get("daily", {})
    fechas, caudales = d.get("time", []), d.get("river_discharge", [])
    lluvia_acum = 0
    if datos:
        lluvia_acum = sum(v or 0 for v in
                          datos["daily"]["precipitation_sum"][1:4])
    eventos = []
    for fecha, caudal in zip(fechas, caudales):
        if caudal is None or fecha < ahora.date().isoformat():
            continue
        if caudal >= RIO_UMBRAL_SEVERO:
            sev, nivel = 3, "avenida mayor, con riesgo alto de desbordamiento"
        elif caudal >= RIO_UMBRAL_IMPORTANTE:
            sev, nivel = 2, "muy crecido, con riesgo de desbordamiento en zonas bajas"
        elif caudal >= RIO_UMBRAL_ATENCION:
            sev, nivel = 1, "muy crecido"
        else:
            continue
        # Lluvia acumulada fuerte sube un nivel (tope 3)
        if lluvia_acum >= 75 and sev < 3:
            sev += 1
        etiqueta = ("hoy" if fecha == ahora.date().isoformat()
                    else f"el {fecha[8:10]}/{fecha[5:7]}")
        eventos.append({
            "id": f"rio_crecido:{fecha}", "tipo": "rio_crecido",
            "fecha": fecha, "severidad": sev,
            "titulo": f"Río Tempoal {nivel} {etiqueta}",
            "detalle": ("El río viene " + nivel + ". Las zonas bajas y "
                        "caminos junto al río pueden inundarse; la "
                        "crecida tarda en bajar, así que hay que estar "
                        "atentos aunque ya no llueva."),
            "detalle_tecnico": (f"Caudal GloFAS {caudal:.0f} m3/s "
                                f"(p95=300, p98=457, p99=658); lluvia "
                                f"acumulada 3 días {lluvia_acum:.0f} mm."),
            "preparar": ("No cruzar vados ni caminos inundados, alejar "
                         "animales y cosas de zonas bajas y seguir los "
                         "avisos de Protección Civil."),
        })
        break  # solo el primer día que rebasa; anti-spam por fecha
    if not eventos and lluvia_acum >= 120:
        fecha = ahora.date().isoformat()
        eventos.append({
            "id": f"inundacion_pluvial:{fecha}",
            "tipo": "inundacion_pluvial", "fecha": fecha, "severidad": 2,
            "titulo": "Riesgo de inundaciones por lluvia acumulada en Tempoal",
            "detalle": ("Ha llovido mucho en pocos días: calles, "
                        "encharcamientos y zonas bajas pueden inundarse "
                        "aunque el río todavía no se desborde."),
            "detalle_tecnico": f"Lluvia acumulada 3 días {lluvia_acum:.0f} mm.",
            "preparar": ("No cruzar calles inundadas y estar atentos a "
                         "los avisos de Protección Civil."),
        })
    return eventos


def snapshot(datos):
    d = datos["daily"]
    return {
        d["time"][i]: {
            "tmax": d["temperature_2m_max"][i],
            "tmin": d["temperature_2m_min"][i],
            "lluvia_prob": d["precipitation_probability_max"][i],
            "lluvia_mm": d["precipitation_sum"][i],
        }
        for i in range(len(d["time"]))
    }


URL_SMN_96H = (
    "https://smn.conagua.gob.mx/es/pronosticos/pronosticossubmenu/"
    "pronostico-extendido-a-96-horas"
)


def corroborar_con_smn():
    """
    Corrobora con la fuente oficial: el Pronóstico Extendido a 96 h
    del SMN (CONAGUA). Devuelve dict con número de frente frío vigente,
    número y fecha del aviso, y si menciona norte/Veracruz/Tamaulipas,
    o None si no se pudo consultar. Nunca inventa: todo sale del PDF
    oficial enlazado en la página del SMN.
    """
    import io
    import re

    try:
        pagina = requests.get(
            URL_SMN_96H, timeout=20,
            headers={"User-Agent": "Mozilla/5.0 ClimaTempoal"},
        )
        pagina.raise_for_status()
        enlaces = re.findall(
            r"https://smn\.conagua\.gob\.mx/tools/DATA/Formularios/"
            r"[^'\" ]*Pron[^'\" ]*96[^'\" ]*\.pdf",
            pagina.text,
        )
        if not enlaces:
            # El enlace puede venir con espacios/acentos sin codificar
            enlaces = re.findall(
                r"[^'\"]*Pronóstico Extendido a 96 Horas_\d+\.pdf",
                pagina.text,
            )
        if not enlaces:
            logger.warning("SMN: no se encontró el PDF del aviso")
            return None
        url_pdf = enlaces[0]
        if url_pdf.startswith("/"):
            url_pdf = "https://smn.conagua.gob.mx" + url_pdf
        elif not url_pdf.startswith("http"):
            url_pdf = "https://smn.conagua.gob.mx/" + url_pdf.lstrip("/")
        pdf = None
        for _ in range(3):
            try:
                pdf = requests.get(
                    url_pdf, timeout=60,
                    headers={"User-Agent": "Mozilla/5.0 ClimaTempoal"},
                )
                pdf.raise_for_status()
                break
            except requests.RequestException:
                pdf = None
        if pdf is None:
            logger.warning("SMN: el PDF oficial no bajó completo")
            return None
        from pypdf import PdfReader

        lector = PdfReader(io.BytesIO(pdf.content))
        texto = "\n".join(
            (pag.extract_text() or "") for pag in lector.pages[:3]
        )
    except Exception as e:
        logger.warning(f"SMN: no se pudo corroborar: {e}")
        return None

    texto_norm = texto.replace("ﬁ", "fi").replace("ﬂ", "fl")
    frentes = re.findall(
        r"frente fr[ií]o\s*(?:n[uú]m\.?|n[uú]mero)?\s*(\d+)",
        texto_norm, flags=re.IGNORECASE,
    )
    aviso = re.search(r"No\.\s*Aviso:\s*(\d+)", texto_norm)
    fecha = re.search(
        r"Ciudad de M[eé]xico a\s*([^\n]+)", texto_norm
    )
    norte = re.search(
        r"[Nn]orte[^.]{0,120}?(\d+)\s*a\s*(\d+)\s*km/h", texto_norm
    )
    return {
        "fuente": "SMN (CONAGUA), Pronóstico Extendido a 96 h",
        "url": URL_SMN_96H,
        "numero_aviso": aviso.group(1) if aviso else None,
        "fecha_aviso": fecha.group(1).strip() if fecha else None,
        "frente_numero": int(frentes[0]) if frentes else None,
        "menciona_veracruz": "Veracruz" in texto_norm,
        "menciona_tamaulipas": "Tamaulipas" in texto_norm,
        "norte_rachas": (
            f"{norte.group(1)} a {norte.group(2)} km/h" if norte else None
        ),
    }


def texto_corroboracion(corroboracion, eventos):
    """Línea corta de fuentes para el público, sin URLs largas."""
    if corroboracion and corroboracion.get("frente_numero"):
        aviso = corroboracion.get("numero_aviso")
        return (
            "Fuente oficial: SMN (CONAGUA)"
            + (f", aviso {aviso}" if aviso else "")
            + f", frente frío número {corroboracion['frente_numero']}. "
            "Datos de Open-Meteo."
        )
    return "Datos de Open-Meteo, corroborados con el aviso del SMN."


def _texto_publico_valido(texto):
    """Sin tecnicismos: nada de km/h, hPa, mm ni porcentajes."""
    if not texto or len(texto.strip()) < 20:
        return False
    t = texto.lower()
    return not re.search(
        r"km/h|hpa|\bmm\b|\d+\s*%|presión atmosférica|"
        r"modelo exagera|sensación térmica|ráfagas de \d", t)


def diagnosticar_con_ia(eventos, datos, corroboracion=None):
    """
    Gemini (respaldo Groq) revisa los eventos detectados: confirma si
    son creíbles para Tempoal o probable error del modelo (ej. nieve
    marcada por aire frío en altura con un frente frío), y lo explica
    en palabras simples. Devuelve (texto, nombre_ia) o (None, None).
    Nunca bloquea el aviso: si la IA falla, el aviso sale sin ella.
    """
    import os

    d = datos["daily"]
    resumen_dias = []
    for i in range(1, min(3, len(d["time"]))):
        resumen_dias.append(
            f"{d['time'][i]}: máxima {d['temperature_2m_max'][i]:.0f}°, "
            f"mínima {d['temperature_2m_min'][i]:.0f}°, "
            f"lluvia {d['precipitation_sum'][i] or 0:.0f} mm "
            f"({d['precipitation_probability_max'][i] or 0:.0f}%), "
            f"ráfagas {d['wind_gusts_10m_max'][i] or 0:.0f} km/h, "
            f"código de clima {d['weather_code'][i]}"
        )
    lista = "\n".join(
        f"- {ev['titulo']}: {ev['detalle']}" for ev in eventos
    )
    oficial = ""
    hay_frente_hoy = any(e["tipo"] == "frente_frio" for e in eventos)
    if corroboracion and corroboracion.get("frente_numero"):
        oficial = (
            f"\nFuente oficial SMN: el frente frío número "
            f"{corroboracion['frente_numero']} está confirmado en la "
            "región. "
            + ("El frente entra hoy.\n" if hay_frente_hoy else
               "OJO: el frente YA PASÓ; lo de mañana es el aire frío "
               "que dejó, no otro frente ni un norte nuevo. No digas "
               "que el frente traerá viento mañana.\n")
        )
    prompt = (
        "Eres el meteorólogo de ClimaTempoal, para Tempoal, Veracruz "
        "(clima cálido, a unos 50 m sobre el nivel del mar; la nieve es "
        "prácticamente imposible ahí). Un sistema automático detectó "
        "estos eventos en el pronóstico de Open-Meteo:\n"
        f"{lista}\n{oficial}\nDatos por día:\n" + "\n".join(resumen_dias) + "\n\n"
        "Tu tarea: escribir UN solo párrafo legible para la gente "
        "común de Tempoal, como MeteoAlert. Primero diagnostica en "
        "silencio si es creíble o error del modelo (ej. nieve marcada "
        "por aire frío en altura: en Tempoal no nieva, dilo simple). "
        "PROHIBIDO: km/h, hPa, mm, porcentajes, 'sensación térmica', "
        "'el modelo exagera', mencionar IA o modelos. El viento se "
        "dice en palabras: tranquilo, fuerte o muy fuerte, y qué "
        "hacer. Di qué se va a sentir, cuándo y qué ponerse o "
        "asegurar. No repitas los números que ya van en el aviso. "
        "Máximo 4 renglones cortos, sin saludos, sin plantilla fija: "
        "varía la forma de decirlo."
    )

    from .narrador import llamar_gemini, llamar_groq

    llave_gemini = os.environ.get("GEMINI_API_KEY")
    if llave_gemini:
        try:
            texto = llamar_gemini(prompt, llave_gemini)
            if texto and _texto_publico_valido(texto):
                return texto.strip()[:700], "Gemini"
            if texto:
                logger.warning("Alertas: diagnóstico con tecnicismos, "
                               "reintenta Groq")
        except Exception as e:
            logger.warning(f"Alertas: Gemini no pudo diagnosticar: {e}")
    llave_groq = os.environ.get("GROQ_API_KEY")
    if llave_groq:
        try:
            texto = llamar_groq(prompt, llave_groq)
            if texto and _texto_publico_valido(texto):
                return texto.strip()[:700], "Groq"
        except Exception as e:
            logger.warning(f"Alertas: Groq no pudo diagnosticar: {e}")
    return None, None


def formatear_aviso(eventos, ahora=None, diagnostico=None, nombre_ia=None,
                    corroboracion=None):
    """Un solo bloque legible para la gente, sin tecnicismos."""
    sev = max(e["severidad"] for e in eventos)
    icono = {1: "⚠️", 2: "🚨", 3: "🆘"}[sev]
    lineas = [f"{icono} <b>AVISO PARA TEMPOAL</b>", ""]
    for ev in eventos:
        lineas.append(f"<b>{ev['titulo']}.</b> {ev['detalle']}")
        lineas.append(f"👉 {ev['preparar']}")
        lineas.append("")
    if diagnostico and _texto_publico_valido(diagnostico):
        lineas.append(diagnostico.strip())
        lineas.append("")
    lineas.append(texto_corroboracion(corroboracion, eventos))
    return "\n".join(lineas).strip()


def _base(base_dir=None):
    return Path(base_dir) if base_dir else Path(__file__).resolve().parent.parent


def cargar_estado(base_dir=None):
    ruta = _base(base_dir) / "docs" / "data" / "alertas-estado.json"
    if ruta.exists():
        try:
            return json.loads(ruta.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass
    return {"avisados": {}, "snapshot": {}, "ultima_revision": None}


def guardar_estado(estado, base_dir=None):
    ruta = _base(base_dir) / "docs" / "data" / "alertas-estado.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(estado, ensure_ascii=False, indent=1),
                    encoding="utf-8")


def publicar_alerta_actual(eventos, ahora, base_dir=None):
    ruta = _base(base_dir) / "docs" / "data" / "alerta-actual.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(
        json.dumps({"actualizada": ahora.isoformat(), "eventos": eventos},
                   ensure_ascii=False, indent=1),
        encoding="utf-8",
    )


def revisar_alertas(base_dir=None, ahora=None, enviar=True, datos=None,
                    forzar=False, datos_rio="auto"):
    ahora = ahora or datetime.now(TZ)
    datos = datos or obtener_datos_alerta()
    if not datos:
        logger.error("Alertas: sin datos de Open-Meteo")
        return []

    estado = cargar_estado(base_dir)
    eventos = detectar_eventos(
        datos, ahora=ahora, snapshot_previo=estado.get("snapshot")
    )
    if datos_rio == "auto":
        datos_rio = obtener_datos_rio()
    eventos = sorted(eventos + detectar_rio(datos_rio, datos, ahora),
                     key=lambda e: (-e["severidad"], e["fecha"]))
    avisados = dict(estado.get("avisados", {}))
    nuevos = eventos if forzar else [
        ev for ev in eventos
        if avisados.get(ev["id"]) is None
        or ev["severidad"] > avisados[ev["id"]]
    ]

    madrugada = ahora.hour >= 23 or ahora.hour < 5 or (
        ahora.hour == 5 and ahora.minute < 30
    )
    hoy = ahora.date().isoformat()
    a_enviar = [
        ev for ev in nuevos
        if not madrugada or ev["severidad"] >= 3 or ev["fecha"] == hoy
    ]

    enviados = []
    if a_enviar:
        ok = True
        if enviar:
            from .telegram_bot import enviar_mensaje_telegram
            corroboracion = corroborar_con_smn()
            diagnostico, nombre_ia = diagnosticar_con_ia(
                a_enviar, datos, corroboracion
            )
            texto_aviso = formatear_aviso(
                a_enviar, ahora, diagnostico, nombre_ia, corroboracion
            )
            ok = enviar_mensaje_telegram(texto_aviso)
            # Facebook (opcional, best-effort): el mismo aviso público
            # en la página; sin secretos se omite y un fallo ahí nunca
            # afecta el aviso de Telegram ni el anti-spam.
            if ok:
                try:
                    from .facebook import publicar_aviso
                    clave = "aviso:" + ",".join(
                        sorted(ev["id"] for ev in a_enviar))
                    publicar_aviso(texto_aviso, clave=clave,
                                   base_dir=base_dir)
                except Exception as e:
                    logger.warning(f"⚠️  Facebook no disponible ({e})")
        if ok:
            enviados = a_enviar
            for ev in a_enviar:
                avisados[ev["id"]] = ev["severidad"]
        else:
            logger.error("Alertas: Telegram no aceptó el aviso")

    limite = (ahora.date() - timedelta(days=2)).isoformat()
    avisados = {
        k: v for k, v in avisados.items() if k.rsplit(":", 1)[-1] >= limite
    }
    estado_nuevo = {
        "avisados": avisados,
        "snapshot": snapshot(datos),
        "ultima_revision": ahora.isoformat(),
    }
    # Solo se guarda (y commitea) si cambió algo de fondo, no por la hora
    if (
        estado_nuevo["avisados"] != estado.get("avisados")
        or estado_nuevo["snapshot"] != estado.get("snapshot")
    ):
        guardar_estado(estado_nuevo, base_dir)
    publicar_alerta_actual(eventos, ahora, base_dir)

    logger.info(
        f"Alertas: {len(eventos)} evento(s) detectado(s), "
        f"{len(enviados)} avisado(s)"
    )
    return enviados
