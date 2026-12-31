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
        "current": ["temperature_2m", "weather_code", "is_day"],
        "timezone": "America/Mexico_City",
        "past_days": 2,
        "forecast_days": 3,
    }
    for intento in range(1, max_reintentos + 1):
        try:
            r = requests.get(URL_API, params=params, timeout=timeout)
            r.raise_for_status()
            return _separar_antier(r.json())
        except requests.RequestException as e:
            logger.warning(f"Alertas: intento {intento} falló: {e}")
    return None


def _separar_antier(datos):
    """
    Con past_days=2 la respuesta trae antier, ayer, hoy, mañana y
    pasado mañana. Todo el módulo asume daily[0]=ayer, daily[1]=hoy
    (detectar_eventos, snapshot, diagnóstico): se aparta el pasado
    completo en datos['daily_previos'] (antier+ayer, para la fase
    del frente) y daily/hourly quedan desde ayer, como antes.
    Corte por fecha (current.time), no por índice fijo; si la API
    no trae antier, no se toca nada.
    """
    try:
        hoy = ((datos.get("current") or {}).get("time") or "")[:10]
        daily = datos.get("daily") or {}
        tiempos = list(daily.get("time") or [])
        if not hoy or hoy not in tiempos:
            return datos
        idx_hoy = tiempos.index(hoy)
        if idx_hoy < 2:
            return datos
        ayer = tiempos[idx_hoy - 1]
        datos["daily_previos"] = {
            k: (v[:idx_hoy] if isinstance(v, list) else v)
            for k, v in daily.items()}
        datos["daily"] = {
            k: (v[idx_hoy - 1:] if isinstance(v, list) else v)
            for k, v in daily.items()}
        hourly = datos.get("hourly") or {}
        horas = list(hourly.get("time") or [])
        corte = next((i for i, t in enumerate(horas)
                      if str(t)[:10] >= ayer), len(horas))
        if corte:
            datos["hourly"] = {
                k: (v[corte:] if isinstance(v, list) else v)
                for k, v in hourly.items()}
    except Exception as e:
        logger.warning(f"Alertas: no se separó antier: {e}")
    return datos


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

    def agregar(tipo, fecha, severidad, titulo, detalle, preparar,
                detalle_tecnico=None):
        # detalle/preparar son PUBLICOS (Telegram, Facebook, web):
        # palabras simples, sin mm, %, km/h ni "sensación". El dato
        # técnico va aparte en detalle_tecnico y solo llega al
        # informe ejecutivo de Protección Civil; formatear_aviso y
        # publicar_alerta_actual nunca lo incluyen.
        ev = {
            "id": f"{tipo}:{fecha}", "tipo": tipo, "fecha": fecha,
            "severidad": severidad, "titulo": titulo,
            "detalle": detalle, "preparar": preparar,
        }
        if detalle_tecnico:
            ev["detalle_tecnico"] = detalle_tecnico
        eventos.append(ev)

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
            # Solo se afirma viento del norte si hay evidencia de
            # norte; el frente también puede dispararse por lluvia
            # (auditoría 28 dic: se inventaba el viento).
            hay_norte = rafagas_norte >= 35 or _es_norte(dir_dom)
            detalle_frente = (
                f"La temperatura máxima cae de {tmax_prev:.0f}° a "
                f"{tmax:.0f}°"
                + (f" (mínima {tmin:.0f}°)" if tmin is not None else "")
                + (", con viento fuerte del norte." if hay_norte
                   else ", con lluvia."))
            agregar(
                "frente_frio", fecha, sev,
                f"Frente frío {etiqueta} en Tempoal",
                detalle_frente,
                "Chamarra gruesa desde temprano"
                + (" y asegurar cosas sueltas." if hay_norte
                   else " y paraguas a la mano."),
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
                "Tormenta eléctrica con lluvia fuerte por ratos.",
                "Evitar estar a la intemperie cuando truene; desconectar "
                "aparatos sensibles.",
                detalle_tecnico=(
                    f"Probabilidad de lluvia {lluvia_prob:.0f}%, "
                    f"{lluvia_mm:.0f} mm esperados en el día."),
            )

        if lluvia_mm >= 25 or lluvia_hora_max >= 10:
            agregar(
                "lluvia_fuerte", fecha, 3,
                f"Lluvia fuerte {etiqueta} en Tempoal",
                "Lluvia fuerte durante el día, con ratos de aguacero.",
                "Paraguas e impermeable; cuidado con encharcamientos y "
                "calles que se inundan.",
                detalle_tecnico=(
                    f"{lluvia_mm:.0f} mm esperados en el día, hasta "
                    f"{lluvia_hora_max:.0f} mm por hora."),
            )
        elif lluvia_mm >= 8 and lluvia_prob >= 80 or lluvia_mm >= 10 and lluvia_prob >= 70:
            agregar(
                "lluvia_importante", fecha, 2,
                f"Lluvia importante {etiqueta} en Tempoal",
                "Lluvia casi segura durante el día.",
                "Salir con paraguas y tiempo extra.",
                detalle_tecnico=(
                    f"Probabilidad de lluvia {lluvia_prob:.0f}%, "
                    f"{lluvia_mm:.0f} mm esperados en el día."),
            )
        elif idx == 2 and prob_manana >= 70 and lluvia_manana_mm >= 3:
            agregar(
                "lluvia_amanece", fecha, 1,
                "Mañana amanece lloviendo en Tempoal",
                "Lluvia casi segura en la madrugada y por la mañana.",
                "Dejar el paraguas listo desde esta noche.",
                detalle_tecnico=(
                    f"Probabilidad {prob_manana:.0f}%, "
                    f"{lluvia_manana_mm:.0f} mm antes de las 10 a.m."),
            )

        if codigos_dia & {71, 73, 75, 77, 85, 86}:
            agregar(
                "nieve_sospechosa", fecha, 1,
                f"El modelo marca nieve {etiqueta} en Tempoal (sospechoso)",
                "Con un frente frío el modelo a veces marca nieve por el "
                "aire frío en altura, aunque en el suelo no llegue a nevar. "
                + ("La mínima esperada es de "
                 f"{tmin:.0f}°." if tmin is not None
                 else "No se espera frío de nieve en el suelo."),
                "No alarmarse todavía; abrigarse por el frío que sí "
                "se espera en el suelo.",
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
                + (f" y máxima de solo {tmax:.0f}°"
                   if tmax is not None else "")
                + ("; se va a sentir todavía más frío con el viento."
                   if sens_min is not None and sens_min <= tmin - 3
                   else "."),
                "Chamarra gruesa, sobre todo temprano y en la noche; "
                "cuidar a niños y adultos mayores.",
                detalle_tecnico=(
                    f"Mínima {tmin:.0f} C, sensación mínima "
                    f"{sens_min:.0f} C"
                    + (f", máxima {tmax:.0f} C." if tmax is not None
                       else ".")
                    if sens_min is not None else None),
            )

        if (tmax is not None and tmax >= 38) or (sens_max is not None and sens_max >= 42):
            sev_calor = 3 if ((tmax or 0) >= 40 or (sens_max or 0) >= 45) else 2
            agregar(
                "calor_extremo", fecha, sev_calor,
                f"Calor extremo {etiqueta} en Tempoal",
                (f"Máxima de {tmax:.0f}°" if tmax is not None
                 else "Calor que se va a sentir muy fuerte")
                + ("; se va a sentir todavía más calor."
                   if sens_max is not None and tmax is not None
                   and sens_max >= tmax + 3 else "."),
                "Riesgo de golpe de calor: agua a la mano, sombra, ropa "
                "ligera y evitar esfuerzo y sol directo al mediodía; "
                "cuidar a niños y adultos mayores.",
                detalle_tecnico=(
                    f"Máxima {tmax:.0f} C, sensación máxima "
                    f"{sens_max:.0f} C, UV máximo {uv:.0f}."
                    if sens_max is not None and tmax is not None
                    else None),
            )
        elif uv >= 11:
            agregar(
                "uv_extremo", fecha, 1,
                f"Sol muy fuerte {etiqueta} en Tempoal",
                "Sol extremo al mediodía: quema la piel en poco tiempo.",
                "Protector solar, gorra y sombra entre 11 a.m. y 4 p.m.",
                detalle_tecnico=f"Índice UV máximo {uv:.0f}.",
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
                    "Ayer casi no se esperaba lluvia para mañana y "
                    "ahora la lluvia es casi segura.",
                    "Paraguas listo desde esta noche.",
                    detalle_tecnico=(
                        f"Probabilidad de lluvia de mañana: de "
                        f"{prob_antes:.0f}% a {prob_ahora:.0f}%."),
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


def _etiqueta_fecha(fecha, hoy):
    """'hoy' / 'mañana' / 'pasado mañana' / 'el 20/12' en simple."""
    delta = (datetime.fromisoformat(fecha).date() - hoy).days
    if delta == 0:
        return "hoy"
    if delta == 1:
        return "mañana"
    if delta == 2:
        return "pasado mañana"
    return f"el {fecha[8:10]}/{fecha[5:7]}"


def _lluvia_pasada_y_pronosticada(datos, hoy):
    """
    (lluvia_ayer_mm o None, lluvia_pronosticada_3d_mm).

    OJO con los índices: obtener_datos_alerta pide past_days=2 y
    _separar_antier deja daily[0]=ayer, daily[1]=hoy, daily[2]=mañana,
    daily[3]=pasado mañana (antier+ayer en daily_previos); el
    reporte diario (main) deja daily[0]=hoy y el pasado en
    daily_previos. En ambos, el pasado nunca desplaza los índices.
    Por eso se busca por FECHA, nunca por índice fijo: la suma de
    3 días es pronóstico (hoy+mañana+pasado mañana), no lluvia que
    ya cayó, y el texto público debe decirlo así.
    """
    if not datos:
        return None, 0
    daily = datos.get("daily", {}) or {}
    por_fecha = dict(zip(daily.get("time", []),
                         daily.get("precipitation_sum", [])))
    ayer = por_fecha.get((hoy - timedelta(days=1)).isoformat())
    pronosticada = sum(
        por_fecha.get((hoy + timedelta(days=i)).isoformat()) or 0
        for i in range(3))
    return ayer, pronosticada


def detectar_rio(datos_rio, datos=None, ahora=None):
    """
    Río Tempoal crecido / inundación. El río responde lento: la
    avenida tarda ~20 h en bajar, así que se vigila hoy y los
    próximos días, no solo el momento de la lluvia. Umbrales por
    percentiles históricos de la celda GloFAS; lluvia pronosticada
    de 3 días (y la de ayer, si hay dato) como factor pluvial.

    Se avisa UNA vez por el PICO de la ventana (severidad máxima y
    su fecha), no por el primer día que rebasa: si hoy rebasa leve
    y en 2-3 días viene la avenida mayor, el aviso sale ya con la
    severidad del pico, dice cuándo empieza a crecer y cuándo es
    el punto más alto, y el id va anclado a la fecha del pico para
    que el anti-spam no tape la avenida ni repita cada día.

    Texto público en palabras; el dato técnico (m3/s, mm) va solo
    en detalle_tecnico, que llega al informe ejecutivo diario de
    Protección Civil (formato.generar_mensaje_completo). Nunca va
    al aviso público ni al JSON público de la web.
    """
    if not datos_rio:
        return []
    ahora = ahora or datetime.now(TZ)
    hoy = ahora.date()
    d = datos_rio.get("daily", {})
    fechas, caudales = d.get("time", []), d.get("river_discharge", [])
    lluvia_ayer, lluvia_pron = _lluvia_pasada_y_pronosticada(datos, hoy)
    # Suelo ya mojado (ayer+hoy) también cuenta como factor pluvial.
    lluvia_hoy = 0
    if datos:
        daily = datos.get("daily", {}) or {}
        por_fecha = dict(zip(daily.get("time", []),
                             daily.get("precipitation_sum", [])))
        lluvia_hoy = por_fecha.get(hoy.isoformat()) or 0
    lluvia_factor = max(lluvia_pron, (lluvia_ayer or 0) + lluvia_hoy)
    detalle_lluvia = (
        f"lluvia pronosticada hoy+2 días {lluvia_pron:.0f} mm"
        + (f", ayer {lluvia_ayer:.0f} mm" if lluvia_ayer is not None
           else ", sin dato de ayer"))
    futuros = [(f, c) for f, c in zip(fechas, caudales)
               if c is not None and f >= hoy.isoformat()]
    eventos = []
    sobre_umbral = [(f, c) for f, c in futuros
                    if c >= RIO_UMBRAL_ATENCION]
    if sobre_umbral:
        fecha_inicio, caudal_inicio = sobre_umbral[0]
        fecha_pico, caudal_pico = max(futuros, key=lambda fc: fc[1])
        if caudal_pico >= RIO_UMBRAL_SEVERO:
            sev, nivel = 3, "avenida mayor, con riesgo alto de desbordamiento"
        elif caudal_pico >= RIO_UMBRAL_IMPORTANTE:
            sev, nivel = 2, "muy crecido, con riesgo de desbordamiento en zonas bajas"
        else:
            sev, nivel = 1, "muy crecido"
        # Lluvia acumulada fuerte sube un nivel (tope 3)
        if lluvia_factor >= 75 and sev < 3:
            sev += 1
        etiqueta_inicio = _etiqueta_fecha(fecha_inicio, hoy)
        etiqueta_pico = _etiqueta_fecha(fecha_pico, hoy)
        if fecha_inicio == fecha_pico:
            cuando = (f"El río ya viene crecido {etiqueta_pico}."
                      if fecha_pico == hoy.isoformat() else
                      f"El río empezará a crecer {etiqueta_pico} y ese "
                      "será su punto más alto.")
        elif fecha_inicio == hoy.isoformat():
            cuando = (f"El río ya viene crecido hoy y seguirá "
                      f"creciendo: su punto más alto se espera "
                      f"{etiqueta_pico}.")
        else:
            cuando = (f"El río empezará a crecer {etiqueta_inicio} y "
                      f"su punto más alto se espera {etiqueta_pico}.")
        eventos.append({
            "id": f"rio_crecido:{fecha_pico}", "tipo": "rio_crecido",
            "fecha": fecha_pico, "severidad": sev,
            "titulo": f"Río Tempoal {nivel} {etiqueta_pico}",
            "detalle": (cuando + " Las zonas bajas y caminos junto "
                        "al río pueden inundarse; la crecida tarda en "
                        "bajar, así que hay que estar atentos aunque "
                        "ya no llueva."),
            "detalle_tecnico": (
                f"Caudal GloFAS pico {caudal_pico:.0f} m3/s el "
                f"{fecha_pico} (inicio de crecida {fecha_inicio} con "
                f"{caudal_inicio:.0f} m3/s; p95=300, p98=457, "
                f"p99=658); {detalle_lluvia}."),
            "preparar": ("No cruzar vados ni caminos inundados, alejar "
                         "animales y cosas de zonas bajas y seguir los "
                         "avisos de Protección Civil."),
        })
    elif lluvia_factor >= 120:
        # Sin río sobre el umbral, pero mucha lluvia en pocos días:
        # decir si ya cayó o si viene, según el dato real.
        ya_cayo = (lluvia_ayer or 0) + lluvia_hoy >= 120
        fecha = hoy.isoformat()
        eventos.append({
            "id": f"inundacion_pluvial:{fecha}",
            "tipo": "inundacion_pluvial", "fecha": fecha, "severidad": 2,
            "titulo": "Riesgo de inundaciones por lluvia acumulada en Tempoal",
            "detalle": (
                ("Ya llovió mucho entre ayer y hoy: calles, "
                 "encharcamientos y zonas bajas pueden inundarse "
                 "aunque el río todavía no se desborde.")
                if ya_cayo else
                ("Viene mucha lluvia en pocos días: calles, "
                 "encharcamientos y zonas bajas pueden inundarse "
                 "aunque el río todavía no se desborde.")),
            "detalle_tecnico": f"Factor pluvial: {detalle_lluvia}.",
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


# Web service oficial SMN (verificado con descarga real 22 dic 2026):
# method=1 PronosticoPorMunicipiosGZ, JSON gz diario 4 días, ~318 KB
# nacional, actualizado cada hora :15. Tempoal: ides=30 (Veracruz),
# idmun=161, lat 21.5223 lon -98.3881. Campos: dloc, tmax, tmin,
# prec, probprec, raf, velvien, dirvieng, desciel. method=3 horario
# 48 h pesa 7.2 MB: no se baja de rutina, el diario basta como
# segunda corroboración; el PDF 96 h sigue para frente/aviso.
URL_SMN_MUNICIPAL = "https://smn.conagua.gob.mx/tools/GUI/webservices/?method=1"
_SMN_MUNICIPAL_CACHE = {"cuando": None, "datos": None}


def obtener_pronostico_smn_tempoal():
    """
    Pronóstico municipal oficial SMN de Tempoal (4 días) o None.

    Cache en proceso y en /tmp (50 min) para no bajar el archivo
    nacional a cada rato; solo se guarda Tempoal ya filtrado.
    """
    import gzip
    import io
    import json as _json
    import os
    import time as _time

    ahora = _time.time()
    cache = _SMN_MUNICIPAL_CACHE
    if cache["datos"] and cache["cuando"] \
            and ahora - cache["cuando"] < 50 * 60:
        return cache["datos"]
    ruta_cache = "/tmp/climatempoal-smn-municipal.json"
    try:
        if os.path.exists(ruta_cache) \
                and ahora - os.path.getmtime(ruta_cache) < 50 * 60:
            with open(ruta_cache, encoding="utf-8") as f:
                datos = _json.load(f)
            cache.update(cuando=ahora, datos=datos)
            return datos
    except Exception:
        pass
    try:
        respuesta = requests.get(
            URL_SMN_MUNICIPAL, timeout=60,
            headers={"User-Agent": "Mozilla/5.0 ClimaTempoal"})
        respuesta.raise_for_status()
        registros = _json.loads(
            gzip.decompress(respuesta.content).decode("utf-8"))
    except Exception as e:
        logger.warning(f"SMN municipal: no se pudo bajar ({e})")
        return None
    datos = {}
    for r in registros:
        if str(r.get("ides")) != "30" or str(r.get("idmun")) != "161":
            continue
        dloc = str(r.get("dloc") or "")
        if len(dloc) < 8:
            continue
        fecha = f"{dloc[:4]}-{dloc[4:6]}-{dloc[6:8]}"

        def _f(clave):
            try:
                return float(r.get(clave))
            except (TypeError, ValueError):
                return None

        datos[fecha] = {
            "tmax": _f("tmax"), "tmin": _f("tmin"),
            "prec": _f("prec"), "probprec": _f("probprec"),
            "rafagas": _f("raf"), "viento": _f("velvien"),
            "direccion": _f("dirvieng"),
            "desciel": r.get("desciel"),
        }
    if not datos:
        logger.warning("SMN municipal: Tempoal (30/161) no vino "
                       "en el archivo")
        return None
    cache.update(cuando=ahora, datos=datos)
    try:
        with open(ruta_cache, "w", encoding="utf-8") as f:
            _json.dump(datos, f)
    except Exception:
        pass
    logger.info("SMN municipal: pronóstico oficial de Tempoal "
                f"listo ({len(datos)} días)")
    return datos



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
            raise RuntimeError("PDF del aviso SMN no encontrado")
        url_pdf = enlaces[0]
        if url_pdf.startswith("/"):
            url_pdf = "https://smn.conagua.gob.mx" + url_pdf
        elif not url_pdf.startswith("http"):
            url_pdf = "https://smn.conagua.gob.mx/" + url_pdf.lstrip("/")
        pdf = None
        for intento_pdf in range(3):
            try:
                pdf = requests.get(
                    url_pdf, timeout=60,
                    headers={"User-Agent": "Mozilla/5.0 ClimaTempoal"},
                )
                pdf.raise_for_status()
                break
            except requests.RequestException:
                pdf = None
                if intento_pdf < 2:
                    import time as _time
                    _time.sleep(2 * (intento_pdf + 1))
        if pdf is None:
            logger.warning("SMN: el PDF oficial no bajó completo")
            raise RuntimeError("PDF del aviso SMN no bajó")
        from pypdf import PdfReader

        lector = PdfReader(io.BytesIO(pdf.content))
        texto = "\n".join(
            (pag.extract_text() or "") for pag in lector.pages[:3]
        )
    except Exception as e:
        logger.warning(f"SMN: no se pudo corroborar: {e}")
        municipal = obtener_pronostico_smn_tempoal()
        if municipal:
            # PDF no leído != aviso sin frente (28 dic 2026).
            return {"fuente": "SMN (CONAGUA), pronóstico municipal",
                    "url": URL_SMN_MUNICIPAL, "numero_aviso": None,
                    "aviso_leido": False,
                    "fecha_aviso": None, "frente_numero": None,
                    "menciona_veracruz": True,
                    "menciona_tamaulipas": False,
                    "menciona_region": True, "norte_rachas": None,
                    "fenomenos": {}, "municipal": municipal}
        return None

    resultado = _parsear_aviso_smn(texto)
    resultado["municipal"] = obtener_pronostico_smn_tempoal()
    return resultado


def _parsear_aviso_smn(texto):
    """Parsea el texto del PDF 96 h del SMN (testeable con fixture).

    Ojo 23 dic 2026 en vivo: el aviso 356 (22 dic) decía
    «A PARTIR DE MAÑANA MIÉRCOLES… EVENTO DE “NORTE” DE FUERTE A
    INTENSO EN EL LITORAL DEL GOLFO». El regex viejo
    «evento de norte» no casaba por las comillas tipográficas y
    fenomenos.norte salía False en producción aunque el frente 14,
    Veracruz y Tamaulipas sí venían: la fase quedaba «futura» y la
    web decía «viene en camino… empieza mañana» ya entrando hoy.
    """
    import re
    from datetime import date, timedelta

    texto_norm = (texto or "").replace("ﬁ", "fi").replace("ﬂ", "fl")
    for a, b in (("“", '"'), ("”", '"'), ("«", '"'), ("»", '"'),
                 ("‘", "'"), ("’", "'")):
        texto_norm = texto_norm.replace(a, b)
    texto_min = texto_norm.lower()
    frentes = re.findall(
        r"frente fr[ií]o\s*(?:n[uú]m\.?|n[uú]mero)?\s*(\d+)",
        texto_norm, flags=re.IGNORECASE)
    aviso = re.search(r"No\.\s*Aviso:\s*(\d+)", texto_norm)
    fecha = re.search(r"Ciudad de M[eé]xico a\s*([^\n]+)", texto_norm)
    fecha_txt = fecha.group(1).strip() if fecha else None
    meses = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4,
             "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
             "septiembre": 9, "octubre": 10, "noviembre": 11,
             "diciembre": 12}
    fecha_aviso = None
    if fecha_txt:
        m = re.search(r"(\d{1,2})\s+de\s+(\w+)\s+del?\s+(\d{4})",
                      fecha_txt.lower())
        if m and m.group(2) in meses:
            fecha_aviso = date(int(m.group(3)), meses[m.group(2)],
                               int(m.group(1)))
    norte = re.search(
        r"evento de\s*\"?norte\"?[^.]{0,200}?(\d+)\s*a\s*(\d+)\s*km/h",
        texto_min, flags=re.DOTALL)
    fenomenos = {
        "norte": bool(re.search(
            r"evento de\s*\"?norte\"?|viento[^.]{0,40}del norte|"
            r"viento[^.]{0,40}norte\b", texto_min)),
        "lluvia": "lluvia" in texto_min,
        "frio": bool(re.search(r"ambiente fr[ií]o|descenso de "
                               r"temperatura|masa de aire fr[ií]o|"
                               r"masa de aire polar", texto_min)),
        "tormenta": "tormenta" in texto_min,
        "granizo": "granizo" in texto_min,
        "niebla": "niebla" in texto_min,
        "calor": bool(re.search(r"ambiente caluroso|onda de calor",
                                texto_min)),
    }
    # Desde cuándo el frente/norte está en la región según el
    # aviso: «a partir de mañana miércoles» en un aviso del martes
    # 22 = miércoles 23, no «mañana» el día que se genera el texto.
    desde = fecha_aviso
    if fecha_aviso and re.search(
            r"a partir de ma[nñ]ana[^.]{0,300}?"
            r"(frente fr[ií]o|evento de\s*\"?norte)",
            texto_min, flags=re.DOTALL):
        desde = fecha_aviso + timedelta(days=1)
    return {
        "aviso_leido": True,
        "fenomenos": fenomenos,
        "menciona_region": ("Veracruz" in texto_norm
                            or "Tamaulipas" in texto_norm),
        "fuente": "SMN (CONAGUA), Pronóstico Extendido a 96 h",
        "url": URL_SMN_96H,
        "numero_aviso": aviso.group(1) if aviso else None,
        "fecha_aviso": fecha_txt,
        "fecha_aviso_iso": fecha_aviso.isoformat()
        if fecha_aviso else None,
        "frente_region_desde": desde.isoformat() if desde else None,
        "frente_numero": int(frentes[0]) if frentes else None,
        "menciona_veracruz": "Veracruz" in texto_norm,
        "menciona_tamaulipas": "Tamaulipas" in texto_norm,
        "norte_rachas": (
            f"{norte.group(1)} a {norte.group(2)} km/h"
            if norte else None),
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
    if corroboracion and corroboracion.get("aviso_leido") is False:
        if corroboracion.get("municipal"):
            return ("Datos de Open-Meteo y pronóstico oficial del "
                    "SMN para Tempoal.")
        return "Datos de Open-Meteo."
    if corroboracion and corroboracion.get("municipal"):
        return ("Datos de Open-Meteo y pronóstico oficial del SMN "
                "para Tempoal.")
    if corroboracion:
        return "Datos de Open-Meteo, corroborados con el aviso del SMN."
    # Sin respuesta del SMN no se afirma corroboracion (28 dic).
    return "Datos de Open-Meteo."


def _contexto_aviso(eventos, datos, corroboracion=None,
                    fase_frente=None, residual_previo=False):
    """Contexto de compuerta para avisos (daily[0]=ayer aquí)."""
    from .verificacion import contexto_desde_datos
    d = datos["daily"]
    daily_desde_hoy = {k: (v[1:] if isinstance(v, list) else v)
                       for k, v in d.items()}
    previos = datos.get("daily_previos") or {
        k: (v[:1] if isinstance(v, list) else v) for k, v in d.items()}
    datos_ctx = dict(datos)
    datos_ctx["daily"] = daily_desde_hoy
    datos_ctx["daily_previos"] = previos
    fase_info = None
    if not fase_frente:
        # Sin fase explícita se calcula de la serie antier..pasado:
        # antes formatear_aviso re-comprobaba sin fase y un aviso
        # «frente mañana» con frente entrando hoy pasaba (23 dic).
        try:
            from .narrador import determinar_fase_frente
            info = determinar_fase_frente(datos_ctx, corroboracion)
            fase_frente = info.get("fase")
            residual_previo = bool(info.get("residual_previo"))
        except Exception:
            fase_frente = None
    if fase_frente:
        fase_info = {"fase": fase_frente,
                     "residual_previo": residual_previo}
    return contexto_desde_datos(
        datos=datos_ctx, corroboracion=corroboracion,
        fase_info=fase_info, eventos=eventos,
        fechas_permitidas=(daily_desde_hoy.get("time") or [])[:3],
        rels_default=[0, 1])


def _texto_publico_valido(texto, fase_frente=None,
                          residual_previo=False, contexto=None):
    """Compuerta completa si hay contexto; si no, tecnicismos+fase."""
    if not texto or len(texto.strip()) < 20:
        return False
    if contexto is not None:
        from .verificacion import verificar_texto
        try:
            return not verificar_texto(texto, contexto)
        except Exception as e:
            logger.warning(f"Alertas: comprobación falló ({e}); "
                           "párrafo IA descartado")
            return False
    t = texto.lower()
    if re.search(
            r"km/h|hpa|\bmm\b|\d+\s*%|presión atmosférica|"
            r"modelo exagera|sensación|ráfagas de \d|m3/s|m³|caudal|"
            r"glofas|índice uv|https?://|www\.", t):
        return False
    if fase_frente:
        import unicodedata
        normalizado = "".join(
            c for c in unicodedata.normalize("NFKD", t)
            if not unicodedata.combining(c))
        from .narrador import _fase_contradice_texto
        if _fase_contradice_texto(normalizado, fase_frente,
                                  residual_previo):
            return False
    return True



def _lineas_smn_municipal(corroboracion):
    municipal = (corroboracion or {}).get("municipal") or {}
    if not municipal:
        return ""
    lineas = ["\nPronóstico oficial SMN municipal Tempoal:"]
    for fecha in sorted(municipal)[:3]:
        m = municipal[fecha]
        lineas.append(
            f"- {fecha}: máxima {m.get('tmax')}°, mínima "
            f"{m.get('tmin')}°, lluvia {m.get('prec')} mm (prob. "
            f"{m.get('probprec')}%), ráfagas {m.get('rafagas')} "
            f"km/h, {m.get('desciel')}.")
    return "\n".join(lineas) + "\n"


def _diagnosticar_con_ia_impl(eventos, datos, corroboracion=None):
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
    # Fase por fecha del evento y datos locales, nunca por descarte:
    # antes, si no había frente HOY se asumía "ya pasó", falso cuando
    # el frente entra mañana o pasado (error 22 dic 2026). Ojo: aquí
    # daily[0] es ayer, daily[1] hoy y daily[2] mañana.
    fecha_hoy = d["time"][1] if len(d["time"]) > 1 else None
    fecha_manana = d["time"][2] if len(d["time"]) > 2 else None
    frente_hoy = any(e["tipo"] == "frente_frio"
                     and e.get("fecha") == fecha_hoy for e in eventos)
    frente_manana = any(e["tipo"] == "frente_frio"
                        and e.get("fecha") == fecha_manana
                        for e in eventos)
    fase_frente = None
    residual_previo = False
    info_fase = None
    if True:
        # Serie completa antier..pasado mañana: daily_previos trae
        # antier+ayer (o se arma con daily[0]=ayer si no vino).
        from .narrador import determinar_fase_frente
        daily_desde_hoy = {
            k: (v[1:] if isinstance(v, list) else v)
            for k, v in d.items()}
        previos = datos.get("daily_previos") or {
            k: (v[:1] if isinstance(v, list) else v)
            for k, v in d.items()}
        info_fase = determinar_fase_frente(
            {"daily": daily_desde_hoy, "daily_previos": previos,
             "hourly": datos.get("hourly") or {}},
            corroboracion)
        fase_frente = info_fase["fase"]
        residual_previo = bool(info_fase.get("residual_previo"))
        if frente_hoy:
            fase_frente = "en_curso"
        elif frente_manana and fase_frente not in ("en_curso",
                                                   "pasada"):
            # El evento fechado mañana es la caída de máxima; si la
            # serie local ya dice que entra hoy (norte/lluvia hoy),
            # la fase es en_curso y mañana es el frío más fuerte,
            # no la llegada (auditoría 23 dic 2026, aviso 01:09).
            fase_frente = "futura"
        numero = (corroboracion or {}).get('frente_numero')
        if not numero:
            fase_frente_local = fase_frente
            if corroboracion and corroboracion.get(
                    "aviso_leido") is False:
                oficial = (
                    "\nNo se pudo leer el aviso del SMN/CONAGUA en "
                    "esta corrida (solo pronóstico municipal): no "
                    "pongas número de frente, no cites el aviso ni "
                    "digas que no confirma frente; describe el "
                    "viento y el frío en palabras.\n")
            elif corroboracion:
                oficial = (
                    "\nFuente oficial SMN: el aviso vigente no "
                    "confirma un frente frío numerado; no lo llames "
                    "frente frío ni pongas número, describe el "
                    "viento y el frío en palabras.\n")
            else:
                oficial = (
                    "\nSin corroboración del SMN/CONAGUA en esta "
                    "corrida: no pongas número de frente ni cites "
                    "al SMN.\n")
            fase_frente = fase_frente_local
        elif fase_frente == "en_curso":
            instruccion = (
                "El frente entra hoy en Tempoal: viento fuerte del "
                "norte en palabras y asegurar cosas sueltas. No digas "
                "que ya pasó, que dejó aire frío ni que apenas viene "
                "en camino.\n")
        elif fase_frente == "futura":
            instruccion = (
                "El frente viene en camino y el cambio empieza "
                "mañana: avisa desde hoy, viento fuerte del norte en "
                "palabras, asegurar cosas sueltas y chamarra buena. "
                "PROHIBIDO decir que este frente ya pasó o que dejó "
                "aire frío."
                + (" Ojo: un frente anterior entró ayer o antier y "
                   "hoy se siente su aire residual; puedes decir "
                   "eso, pero este es otro que viene.\n"
                   if residual_previo else "\n"))
        elif fase_frente == "pasada":
            instruccion = (
                "OJO: el frente YA PASÓ; lo de hoy/mañana es el aire "
                "frío que dejó, no otro frente ni un norte nuevo. No "
                "digas que viene en camino.\n")
        else:
            instruccion = (
                "En Tempoal no hay señal local clara de fase: no "
                "digas que ya pasó, que dejó aire frío ni que viene "
                "en camino; describe solo los eventos detectados.\n")
        if numero:
            oficial = (
                f"\nFuente oficial SMN: el frente frío número {numero} "
                "está confirmado en el país. " + instruccion
            )
    prompt = (
        "Eres el meteorólogo de ClimaTempoal, para Tempoal, Veracruz "
        "(clima cálido, a unos 50 m sobre el nivel del mar; la nieve es "
        "prácticamente imposible ahí). Un sistema automático detectó "
        "estos eventos en el pronóstico de Open-Meteo:\n"
        f"{lista}\n{oficial}" + _lineas_smn_municipal(corroboracion)
        + "\nDatos por día:\n" + "\n".join(resumen_dias) + "\n\n"
        "Tu tarea: escribir UN solo párrafo legible para la gente "
        "común de Tempoal, como MeteoAlert. Primero diagnostica en "
        "silencio si es creíble o error del modelo (ej. nieve marcada "
        "por aire frío en altura: en Tempoal no nieva, dilo simple). "
        "PROHIBIDO: km/h, hPa, mm, porcentajes, 'sensación', caudal, "
        "m3/s, "
        "'el modelo exagera', mencionar IA o modelos. El viento se "
        "dice en palabras: tranquilo, fuerte o muy fuerte, y qué "
        "hacer. Di qué se va a sentir, cuándo y qué ponerse o "
        "asegurar. No repitas los números que ya van en el aviso. "
        "Máximo 4 renglones cortos, sin saludos, sin plantilla fija: "
        "varía la forma de decirlo."
    )

    from .narrador import _generar_con_compuerta
    from .verificacion import verificar_texto

    ctx = _contexto_aviso(
        eventos, datos, corroboracion, fase_frente,
        residual_previo and fase_frente == "futura")
    llave_gemini = os.environ.get("GEMINI_API_KEY") or ""
    llave_groq = os.environ.get("GROQ_API_KEY") or ""
    if not corroboracion:
        logger.warning("Alertas: SMN/CONAGUA no corroboró; aviso "
                       "sin número de frente")
    # La compuerta comprueba contra datos locales + SMN antes de
    # publicar; si la IA afirma algo falso reescribe con el motivo
    # y si ambas fallan el aviso sale solo con eventos deterministas.
    texto = _generar_con_compuerta(
        prompt, llave_gemini, llave_groq, "Alertas",
        lambda t: verificar_texto(t, ctx))
    if texto:
        return texto.strip()[:700], "IA verificada"
    return None, None


def diagnosticar_con_ia(eventos, datos, corroboracion=None):
    """Diagnóstico IA best-effort TOTAL (auditoría 28 dic 2026):
    cualquier excepción (datos raros, compuerta, red) devuelve
    (None, None) y el aviso determinista sale igual."""
    try:
        return _diagnosticar_con_ia_impl(eventos, datos,
                                         corroboracion)
    except Exception as e:
        logger.warning(f"Alertas: diagnóstico IA falló ({e}); "
                       "aviso sin IA")
        return None, None


def ajustar_eventos_por_fase(eventos, datos, corroboracion=None):
    """Reconcilia títulos deterministas con la fase real del frente.

    El detector fecha el evento frente_frio el día de la caída de
    máxima (mañana), pero la entrada puede ser hoy: el título
    «Frente frío mañana» contradecía la tarjeta «entra hoy» y la
    compuerta solo verificaba el párrafo de la IA, no el título.
    Si la fase local es en_curso, el evento se nombra hoy y el
    detalle aclara que mañana es el frío más fuerte. Devuelve
    copia; no muta los eventos originales (id/fecha anti-spam
    intactos)."""
    try:
        d = datos["daily"]
        daily_desde_hoy = {k: (v[1:] if isinstance(v, list) else v)
                           for k, v in d.items()}
        previos = datos.get("daily_previos") or {
            k: (v[:1] if isinstance(v, list) else v)
            for k, v in d.items()}
        from .narrador import determinar_fase_frente
        info = determinar_fase_frente(
            {"daily": daily_desde_hoy, "daily_previos": previos,
             "hourly": datos.get("hourly") or {}},
            corroboracion)
    except Exception:
        return list(eventos)
    if info.get("fase") != "en_curso":
        return list(eventos)
    fecha_hoy = (daily_desde_hoy.get("time") or [None])[0]
    salida = []
    for ev in eventos:
        ev = dict(ev)
        if ev.get("tipo") == "frente_frio" and \
                ev.get("fecha") != fecha_hoy:
            ev["titulo"] = "Frente frío hoy en Tempoal"
            detalle = str(ev.get("detalle") or "")
            if "mañana" not in detalle.lower():
                ev["detalle"] = (
                    "Está entrando hoy con viento fuerte del "
                    "norte; mañana será el día más frío. "
                    + detalle).strip()
        salida.append(ev)
    return salida


def formatear_aviso(eventos, ahora=None, diagnostico=None, nombre_ia=None,
                    corroboracion=None, contexto=None):
    """Un solo bloque legible para la gente, sin tecnicismos."""
    sev = max(e["severidad"] for e in eventos)
    icono = {1: "⚠️", 2: "🚨", 3: "🆘"}[sev]
    lineas = [f"{icono} <b>AVISO PARA TEMPOAL</b>", ""]
    # Última red: el texto determinista también pasa la compuerta
    # de fase; un título «frente mañana» con fase en_curso se
    # corrige a hoy en vez de salir contradictorio.
    fase_ctx = (contexto or {}).get("fase")
    if fase_ctx in ("en_curso", "pasada"):
        eventos = [
            {**ev,
             "titulo": str(ev.get("titulo", "")).replace(
                 "Frente frío mañana", "Frente frío hoy").replace(
                 "frente frío mañana", "frente frío hoy")}
            if ev.get("tipo") == "frente_frio" else ev
            for ev in eventos]
    for ev in eventos:
        lineas.append(f"<b>{ev['titulo']}.</b> {ev['detalle']}")
        lineas.append(f"👉 {ev['preparar']}")
        lineas.append("")
    if diagnostico and _texto_publico_valido(
            diagnostico, contexto=contexto):
        lineas.append(diagnostico.strip())
        lineas.append("")
    lineas.append(texto_corroboracion(corroboracion, eventos))
    texto = "\n".join(lineas).strip()
    # Compuerta del texto COMPLETO armado (eventos deterministas
    # + párrafo IA): cada parte pasaba sola y el conjunto se
    # contradecía (chamarra gruesa vs chaqueta ligera, viento
    # fuerte vs tranquilo; avisos 26/27 dic 2026). Si el párrafo
    # IA es el que contradice, se retira y sale solo el aviso
    # determinista verificado.
    if contexto is not None and diagnostico:
        from .verificacion import verificar_texto
        limpio = re.sub(r"</?b>", "", texto)
        try:
            motivos = verificar_texto(limpio, contexto,
                                      max_lineas=30,
                                      max_caracteres=2000)
        except Exception as e:
            logger.warning(
                "Aviso armado: comprobación falló (%s); se retira "
                "el párrafo de IA", e)
            motivos = ["comprobación falló"]
        if motivos:
            logger.warning(
                "Aviso armado no pasó la compuerta (%s); se retira "
                "el párrafo de IA", "; ".join(motivos))
            sin_ia = [l for l in lineas
                      if l != diagnostico.strip()]
            texto = "\n".join(sin_ia).strip()
    return texto


def _base(base_dir=None):
    return Path(base_dir) if base_dir else Path(__file__).resolve().parent.parent


def cargar_estado(base_dir=None):
    """Estado anti-spam: dict válido, o None si está corrupto.

    Corrupto (JSON ilegible, no-dict o campos con tipo equivocado,
    p. ej. conflicto de merge o escritura cortada) NO equivale a
    "nada avisado": eso re-avisaba todo por Telegram/Facebook, y un
    no-dict tumbaba la revisión con AttributeError (auditoría
    28 dic). Quien llama falla cerrado y no sobrescribe el archivo.
    """
    ruta = _base(base_dir) / "docs" / "data" / "alertas-estado.json"
    if not ruta.exists():
        return {"avisados": {}, "snapshot": {}, "ultima_revision": None}
    try:
        estado = json.loads(ruta.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        logger.error(f"❌ Alertas: estado corrupto en {ruta} ({e})")
        return None
    avisados = estado.get("avisados") if isinstance(estado, dict) else None
    snapshot_guardado = (estado.get("snapshot")
                         if isinstance(estado, dict) else None)
    if (not isinstance(avisados, dict)
            or not isinstance(snapshot_guardado, dict)
            or any(not isinstance(k, str)
                   or not isinstance(v, (int, float))
                   or isinstance(v, bool)
                   for k, v in avisados.items())
            or any(not isinstance(v, dict)
                   for v in snapshot_guardado.values())):
        logger.error(f"❌ Alertas: estado corrupto en {ruta} "
                     "(estructura inválida)")
        return None
    return estado


def _escribir_json_atomico(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    import os as _os
    temporal = ruta.with_name(f".{ruta.name}.{_os.getpid()}.tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    _os.replace(temporal, ruta)


def guardar_estado(estado, base_dir=None):
    ruta = _base(base_dir) / "docs" / "data" / "alertas-estado.json"
    _escribir_json_atomico(ruta, estado)


# Únicos campos que pueden salir al JSON público de la web.
# detalle_tecnico (caudal m3/s, mm, %) es solo para Protección
# Civil y NUNCA se publica aquí.
CAMPOS_PUBLICOS = ("id", "tipo", "fecha", "severidad", "titulo",
                   "detalle", "preparar")


def publicar_alerta_actual(eventos, ahora, base_dir=None):
    ruta = _base(base_dir) / "docs" / "data" / "alerta-actual.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    publicos = [{k: ev[k] for k in CAMPOS_PUBLICOS if k in ev}
                for ev in eventos]
    _escribir_json_atomico(
        ruta, {"actualizada": ahora.isoformat(), "eventos": publicos})


def revisar_alertas(base_dir=None, ahora=None, enviar=True, datos=None,
                    forzar=False, datos_rio="auto",
                    corroboracion=None):
    ahora = ahora or datetime.now(TZ)
    datos = datos or obtener_datos_alerta()
    if not datos:
        # Fallo visible: devolver [] dejaba el workflow en verde con
        # la vigilancia caída y la alerta web vieja sin actualizar.
        logger.error("Alertas: sin datos de Open-Meteo")
        raise RuntimeError("Alertas: sin datos de Open-Meteo")

    estado = cargar_estado(base_dir)
    estado_corrupto = estado is None
    if estado_corrupto:
        estado = {"avisados": {}, "snapshot": {}}
    eventos = detectar_eventos(
        datos, ahora=ahora, snapshot_previo=estado.get("snapshot")
    )
    if datos_rio == "auto":
        datos_rio = obtener_datos_rio()
    eventos = sorted(eventos + detectar_rio(datos_rio, datos, ahora),
                     key=lambda e: (-e["severidad"], e["fecha"]))
    if estado_corrupto:
        # La web sí refleja los eventos; Telegram/Facebook no salen
        # (sin anti-spam fiable se duplicaría) y el archivo corrupto
        # no se sobrescribe: se repara desde el historial de git.
        publicar_alerta_actual(eventos, ahora, base_dir)
        raise RuntimeError(
            "Alertas: estado anti-spam corrupto, no se envió nada")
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

    smn_intentado = corroboracion is not None
    if a_enviar and enviar and corroboracion is None:
        # Corroborar ANTES de nombrar el evento: con SMN en la
        # región hoy + viento fuerte local hoy, el frente entra
        # hoy aunque la caída sea mañana (23 dic 2026). Una sola
        # vez por corrida: si ya dio None no se reintenta abajo.
        smn_intentado = True
        corroboracion = corroborar_con_smn()
        smn_intentado = True
    a_enviar = ajustar_eventos_por_fase(a_enviar, datos,
                                        corroboracion)
    eventos = ajustar_eventos_por_fase(eventos, datos,
                                       corroboracion)
    enviados = []
    fallo_telegram = False
    if a_enviar:
        ok = True
        if enviar:
            from .telegram_bot import enviar_mensaje_telegram
            if corroboracion is None and not smn_intentado:
                # Solo si no se intento ya: si el SMN cayo, pedirlo
                # otra vez en la misma corrida solo suma minutos de
                # timeout (PDF 3x60 s + municipal 60 s) al aviso.
                smn_intentado = True
                corroboracion = corroborar_con_smn()
            try:
                diagnostico, nombre_ia = diagnosticar_con_ia(
                    a_enviar, datos, corroboracion
                )
            except Exception as e:
                logger.warning(f"Alertas: diagnóstico IA falló "
                               f"({e}); aviso sin IA")
                diagnostico, nombre_ia = None, None
            try:
                contexto_aviso = _contexto_aviso(
                    a_enviar, datos, corroboracion)
            except Exception as e:
                logger.warning(f"Alertas: contexto falló ({e}); "
                               "aviso determinista sin IA")
                contexto_aviso = None
                diagnostico = None
            texto_aviso = formatear_aviso(
                a_enviar, ahora, diagnostico, nombre_ia, corroboracion,
                contexto=contexto_aviso
            )
            # Sin enlace «Compártelo» en el texto público (decisión
            # de Genaro 2026-12-21: en Facebook parece sospechoso).
            clave_aviso = "aviso:" + ",".join(
                sorted(ev["id"] for ev in a_enviar))
            ok = enviar_mensaje_telegram(texto_aviso)
            # Facebook (opcional, best-effort): el mismo aviso público
            # en la página; sin secretos se omite y un fallo ahí nunca
            # afecta el aviso de Telegram ni el anti-spam.
            if ok:
                try:
                    from .facebook import configurado, publicar_aviso
                    post_id = publicar_aviso(
                        texto_aviso, clave=clave_aviso,
                        base_dir=base_dir)
                    if not post_id and configurado():
                        # El anti-spam se marca por Telegram: este
                        # aviso ya no se reintentará en Facebook.
                        # Que al menos quede como error visible.
                        logger.error(
                            "❌ Alertas: el aviso salió por Telegram "
                            "pero NO en Facebook y no se reintentará "
                            "solo (anti-spam ya marcado)")
                    if post_id:
                        from .compartir import (
                            actualizar_compartir_aviso)
                        actualizar_compartir_aviso(
                            post_id, texto_aviso, base_dir=base_dir,
                            clave=clave_aviso)
                except Exception as e:
                    logger.warning(f"⚠️  Facebook no disponible ({e})")
        if ok:
            enviados = a_enviar
            if enviar:
                # Con enviar=False (prueba --sin-enviar) NO se marca
                # el anti-spam: marcarlo suprimía el aviso real de
                # la siguiente revisión horaria.
                for ev in a_enviar:
                    avisados[ev["id"]] = ev["severidad"]
        else:
            logger.error("Alertas: Telegram no aceptó el aviso")
            fallo_telegram = True

    limite = (ahora.date() - timedelta(days=2)).isoformat()
    avisados = {
        k: v for k, v in avisados.items() if k.rsplit(":", 1)[-1] >= limite
    }
    estado_nuevo = {
        "avisados": avisados,
        "snapshot": snapshot(datos),
        "ultima_revision": ahora.isoformat(),
    }
    # Solo se guarda (y commitea) si cambió algo de fondo, no por la
    # hora. Una prueba sin enviar tampoco toca el estado (snapshot
    # incluido: consumirlo tapaba el cambio brusco siguiente).
    if enviar and (
        estado_nuevo["avisados"] != estado.get("avisados")
        or estado_nuevo["snapshot"] != estado.get("snapshot")
    ):
        guardar_estado(estado_nuevo, base_dir)
    publicar_alerta_actual(eventos, ahora, base_dir)

    # Presentación de Facebook con el clima del momento (best-effort):
    # cada revisión horaria, solo si cambió; un fallo (p. ej. falta
    # pages_manage_metadata en el token) nunca afecta las alertas.
    if enviar:
        try:
            actual = datos.get("current") or {}
            from .facebook import actualizar_presentacion
            actualizar_presentacion(
                actual.get("temperature_2m"),
                actual.get("weather_code"),
                base_dir=base_dir)
        except Exception as e:
            logger.warning(f"⚠️  Presentación Facebook no disponible ({e})")

    logger.info(
        f"Alertas: {len(eventos)} evento(s) detectado(s), "
        f"{len(enviados)} avisado(s)"
    )
    if fallo_telegram:
        # Estado/web ya guardados y anti-spam sin marcar (se
        # reintenta la próxima hora), pero el workflow debe salir
        # en rojo: en verde, un token roto pasaba inadvertido.
        raise RuntimeError("Alertas: Telegram no aceptó el aviso")
    return enviados
