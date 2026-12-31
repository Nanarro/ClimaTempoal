"""
Módulo de formateo de mensajes para Telegram
"""

from datetime import date, datetime
from .grafica_navidad import frase_rango_minima
from .interpretador import interpretar_bloque, interpretar_dia
from .utils import (logger, DIAS_ESP, MESES_ESP, formatear_fecha_completa,
                    obtener_hora_mexico)

def obtener_icono_clima(codigo):
    """
    Convierte código WMO en emoji descriptivo
    https://open-meteo.com/en/docs
    """
    iconos = {
        0: "☀️",      # Despejado
        1: "🌤️",     # Principalmente despejado
        2: "⛅",     # Parcialmente nublado
        3: "☁️",     # Nublado
        45: "🌫️",    # Niebla
        48: "🌫️",    # Niebla con escarcha
        51: "🌦️",    # Llovizna ligera
        53: "🌧️",    # Llovizna moderada
        55: "🌧️",    # Llovizna densa
        61: "🌧️",    # Lluvia ligera
        63: "🌧️",    # Lluvia moderada
        65: "⛈️",     # Lluvia intensa
        71: "🌨️",    # Nevada ligera
        73: "🌨️",    # Nevada moderada
        75: "❄️",     # Nevada intensa
        80: "🌦️",    # Chubascos ligeros
        81: "⛈️",     # Chubascos moderados
        82: "⛈️",     # Chubascos violentos
        95: "⛈️",     # Tormenta
        96: "⛈️",     # Tormenta con granizo ligero
        99: "⛈️"      # Tormenta con granizo fuerte
    }
    return iconos.get(codigo, "🌡️")

def formatear_linea_horaria(hora, temp, sensacion, prob_lluvia, viento, uv):
    """Formatea una línea del pronóstico horario (nulo-segura: un
    null de Open-Meteo se muestra como —, nunca tumba el ejecutivo)."""
    def _n(v):
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    prob_lluvia, viento, uv, temp = _n(prob_lluvia), _n(viento), _n(uv), _n(temp)
    prob_cmp = prob_lluvia or 0
    viento_cmp = viento or 0
    uv_cmp = uv or 0
    # Determinar icono principal
    if prob_cmp > 70:
        icono = "⛈️"
    elif prob_cmp > 40:
        icono = "🌧️"
    elif temp is not None and temp < 16:
        icono = "🥶"
    elif temp is not None and temp > 32:
        icono = "🥵"
    elif temp is not None and 18 <= temp <= 25:
        icono = "🍃"
    else:
        icono = "☁️"
    
    # Agregar indicadores especiales
    alertas = ""
    if viento_cmp > 40:
        alertas += "💨"
    if uv_cmp >= 8:
        alertas += "☀️"
    
    temp_txt = f"{temp:4.1f}°C" if temp is not None else "   —°C"
    prob_txt = f"{prob_lluvia:>2}%" if prob_lluvia is not None else " —%"
    viento_txt = f"{viento:>2.0f}km/h" if viento is not None else " —km/h"
    return (
        f"<code>{hora}h|{icono} {temp_txt}"
        f"|💧{prob_txt}"
        f"|💨{viento_txt}"
        f"{' ' + alertas if alertas else ''}</code>\n"
    )

def generar_resumen_ejecutivo(current, daily):
    """Genera resumen ejecutivo del día"""
    try:
        temp_actual = current.get('temperatura', 0)
        temp_max = daily['temperature_2m_max'][0]
        temp_min = daily['temperature_2m_min'][0]
        lluvia = daily['precipitation_sum'][0]
        prob_lluvia = daily.get('precipitation_probability_max', [0])[0]
        
        resumen = "📋 <b>RESUMEN EJECUTIVO:</b> "
        
        # Condición de lluvia
        if lluvia > 20:
            resumen += "⛈️ Día muy lluvioso. "
        elif lluvia > 5:
            resumen += "🌧️ Lluvias moderadas. "
        elif prob_lluvia > 40:
            resumen += "☁️ Probabilidad de lluvia. "
        else:
            resumen += "☀️ Día seco. "
        
        # Temperatura
        if temp_max > 36:
            resumen += "🔥 Calor extremo. "
        elif temp_max > 32:
            resumen += "🥵 Calor intenso. "
        elif temp_max < 18:
            resumen += "🧥 Fresco. "
        elif temp_min < 10:
            resumen += "❄️ Madrugada fría. "
        else:
            resumen += "🌡️ Temperatura agradable. "
        
        # Recomendación
        if lluvia > 10:
            resumen += "☂️ Lleva paraguas."
        elif temp_max > 34:
            resumen += "💧 Hidrátate bien."
        elif temp_min < 12:
            resumen += "🧣 Abrígate en la mañana."

        # Lluvia esperada hoy en mm: el dato que faltaba en el
        # ejecutivo (el total del día, no solo la probabilidad).
        mm_hoy = round(float(lluvia or 0), 1)
        resumen += f" 💧 Lluvia esperada hoy: {mm_hoy:g} mm."

        return " ".join(resumen.split()) + "\n"
        
    except Exception as e:
        logger.error(f"Error generando resumen: {e}")
        return ""

def generar_pronostico_3_dias(daily):
    """Genera pronóstico compacto de 3 días"""
    try:
        msg = "\n📅 <b>PRÓXIMOS 3 DÍAS:</b>\n"
        
        for i in range(1, min(4, len(daily['time']))):
            fecha = datetime.strptime(daily['time'][i], "%Y-%m-%d")
            dia = DIAS_ESP.get(fecha.strftime("%A"), "DÍA")
            dia_num = fecha.strftime("%d/%m")
            
            temp_max = daily['temperature_2m_max'][i]
            temp_min = daily['temperature_2m_min'][i]
            lluvia = daily['precipitation_sum'][i]
            prob_lluvia = daily.get('precipitation_probability_max', [0] * 7)[i]
            codigo = daily.get('weather_code', [0] * 7)[i]
            
            icono = obtener_icono_clima(codigo)
            
            msg += f"{icono} <b>{dia} {dia_num}</b>: {round(temp_min)}° - {round(temp_max)}°C"
            
            if lluvia > 5:
                msg += f" | 💧 {round(lluvia)}mm"
            elif prob_lluvia > 50:
                msg += f" | 💧 {prob_lluvia}%"
            
            msg += "\n"
        
        return msg
        
    except Exception as e:
        logger.error(f"Error generando pronóstico 3 días: {e}")
        return ""

def generar_estadisticas_semana(daily):
    """Genera estadísticas de la semana"""
    try:
        temp_max_semana = max(daily['temperature_2m_max'])
        temp_min_semana = min(daily['temperature_2m_min'])
        lluvia_total = sum(daily['precipitation_sum'])
        viento_max = max(daily['wind_gusts_10m_max'])
        
        msg = "\n📊 <b>ESTADÍSTICAS SEMANALES:</b>\n"
        msg += f"   🔥 Máxima: {round(temp_max_semana)}°C\n"
        msg += f"   🧊 Mínima: {round(temp_min_semana)}°C\n"
        msg += f"   💧 Lluvia acumulada: {round(lluvia_total, 1)} mm\n"
        msg += f"   💨 Viento máximo: {round(viento_max)} km/h\n"
        
        return msg
        
    except Exception as e:
        logger.error(f"Error generando estadísticas: {e}")
        return ""

def linea_publica_rio(eventos_rio):
    """Aviso del río/inundación en palabras simples para el caption
    público (sin caudal, mm ni tecnicismos), o None si no hay."""
    if not eventos_rio:
        return None
    ev = max(eventos_rio, key=lambda e: e.get('severidad', 1))
    titulo = str(ev.get('titulo') or '').strip()
    if not titulo:
        return None
    return (f"🌊 <b>Ojo:</b> {titulo[0].lower()}{titulo[1:]}. "
            "No cruzar vados ni caminos inundados; zonas bajas "
            "atentas a Protección Civil.")


def generar_mensaje_completo(data, alertas, eventos_especiales,
                            ensemble=None, semana_narrativa=None,
                            explicacion_alertas=None, eventos_rio=None):
    """
    Genera el mensaje completo formateado para Telegram.

    El texto del reporte es el resumen ejecutivo de siempre
    (condiciones actuales con viento, pronóstico horario con las
    temperaturas y el viento a lo largo del día, próximos 3 días y
    estadísticas de la semana), más lo inteligente del interpretador:
    resumen decisivo del día, comparación especial solo en casos
    excepcionales, presión del día si anuncia algo y recomendación
    práctica.

    Los 3 bloques mañana/tarde/noche NO van en este texto: ya están
    en el caption de la tarjeta, y repetirlos aquí duplicaba el
    mensaje en el canal.

    Con `ensemble`, las probabilidades de lluvia (y de lluvia fuerte)
    son las reales del ensemble ECMWF; sin él, las deterministas.
    El parámetro es opcional para no romper a quien llama sin él
    (main.py debe pasar ensemble=ensemble para que el texto use las
    probabilidades reales, como ya hace el caption de la tarjeta).

    Con `semana_narrativa` (texto del narrador Gemini, opcional), se
    agrega la sección "LA SEMANA EN TEMPOAL" justo después de
    "PRÓXIMOS 3 DÍAS". Sin ella, la sección no aparece.

    La narrativa del día ya NO va en este texto: vive solo en el
    caption de la tarjeta (mezclada con las viñetas), porque aquí
    se repetía y al resumen ejecutivo no le aportaba nada.

    Con `explicacion_alertas` (texto del narrador Gemini, opcional), la
    explicación va dentro de la sección de alertas, justo después de
    las líneas de alerta (solo cuando hay alertas). Sin ellos, el
    mensaje queda exactamente como antes.

    Con `eventos_rio` (de vigilancia.detectar_rio), este texto —el
    ejecutivo de Protección Civil, no el caption público— trae la
    sección del río con su detalle técnico (caudal GloFAS en m3/s y
    lluvia acumulada). Es la ruta por la que el dato técnico llega a
    Protección Civil: nunca va al caption, al aviso público ni al
    JSON público de la web.
    """
    try:
        current = data.get('current') or {}
        hourly = data.get('hourly') or {}
        daily = data['daily']

        # Condiciones actuales
        temp_actual = current.get('temperature_2m', 0)
        sensacion = current.get('apparent_temperature', 0)
        humedad = current.get('relative_humidity_2m', 0)
        viento_actual = current.get('wind_speed_10m', 0)

        # Sol (opcional: si Open-Meteo no trae amanecer/atardecer, se
        # omite la línea y el reporte sigue; antes un solo campo
        # faltante tumbaba todo el mensaje)
        linea_sol = ""
        try:
            amanecer = daily.get('sunrise') or []
            atardecer = daily.get('sunset') or []
            sunrise = datetime.fromisoformat(amanecer[0]).strftime("%H:%M")
            sunset = datetime.fromisoformat(atardecer[0]).strftime("%H:%M")
            linea_sol = f"   Amanecer: {sunrise} | Atardecer: {sunset}\n"
        except (IndexError, ValueError, TypeError):
            logger.warning("Sin datos de amanecer/atardecer, se omite la línea")

        bloques = obtener_bloques_diarios(data, ensemble=ensemble)
        dia = interpretar_dia(bloques, daily,
                              confianza=nivel_confianza(bloques)[0])

        # Construir mensaje
        msg = "🚨 <b>MONITOREO PROTECCIÓN CIVIL TEMPOAL</b> 🚨\n"
        msg += f"📅 <i>{formatear_fecha_completa()}</i>\n\n"

        # Resumen ejecutivo (de siempre)
        msg += generar_resumen_ejecutivo(
            {'temperatura': temp_actual, 'sensacion': sensacion,
             'humedad': humedad},
            daily
        )

        # Resumen decisivo del día (+ advertencia si el pronóstico
        # es poco seguro)
        msg += f"{dia['resumen']}\n"
        if dia['advertencia']:
            msg += f"{dia['advertencia']}\n"

        msg += "\n━━━━━━━━━━━━━━━━━━━━\n\n"

        # Condiciones actuales
        msg += "🌡️ <b>CONDICIONES ACTUALES:</b>\n"
        msg += f"   Temperatura: {round(temp_actual, 1)}°C\n"
        msg += f"   Sensación térmica: {round(sensacion, 1)}°C\n"
        msg += f"   Humedad: {round(humedad)}%\n"
        msg += f"   Viento: {round(viento_actual, 1)} km/h\n"
        msg += linea_sol

        msg += "\n━━━━━━━━━━━━━━━━━━━━\n"

        # Pronóstico horario (24h): temperaturas y viento a lo
        # largo del día
        msg += "\n<b>PRONÓSTICO HORARIO (24h):</b>\n"

        times = hourly.get('time') or []
        temps = hourly.get('temperature_2m') or []
        sensaciones = hourly.get('apparent_temperature') or []
        probs = hourly.get('precipitation_probability') or []
        vientos = hourly.get('wind_gusts_10m') or []
        uv_indices = hourly.get('uv_index', [0] * len(times))

        # Registro COMPLETO de las 24 horas de hoy (daily[0]): el
        # ejecutivo de Protección Civil nunca se recorta a cada 3 h
        # (auditoría 28 dic: el título decía 24h y salían 8 líneas).
        hoy_iso = (daily.get('time') or [None])[0]
        indices_hoy = [i for i, t in enumerate(times)
                       if str(t)[:10] == hoy_iso] or \
            list(range(min(24, len(times))))
        def _en(arr, i):
            return arr[i] if i < len(arr) else None
        for i in indices_hoy[:24]:
            try:
                dt = datetime.fromisoformat(times[i])
                msg += formatear_linea_horaria(
                    dt.strftime("%H"), _en(temps, i),
                    _en(sensaciones, i), _en(probs, i),
                    _en(vientos, i), _en(uv_indices, i))
            except Exception as e:
                logger.warning(f"Error formateando hora {i}: {e}")

        msg += "\n━━━━━━━━━━━━━━━━━━━━\n"

        # Comparación especial (solo días excepcionales) y presión
        if dia['especial']:
            msg += f"\n📌 {dia['especial']}\n"
        if dia['presion']:
            msg += f"\n{dia['presion']}\n"

        # Recomendación práctica, solo cuando aplica
        if dia['recomendacion']:
            msg += f"\n💡 {dia['recomendacion']}\n"

        # Pronóstico 3 días
        msg += generar_pronostico_3_dias(daily)

        # Narrativa semanal con Gemini (solo si el narrador devolvió
        # texto validado; si no, la sección no aparece)
        if semana_narrativa and str(semana_narrativa).strip():
            msg += "\n📅 <b>LA SEMANA EN TEMPOAL:</b>\n"
            for linea in str(semana_narrativa).strip().splitlines():
                if linea.strip():
                    msg += f"{linea.strip()}\n"

        msg += "\n━━━━━━━━━━━━━━━━━━━━\n"

        # Eventos especiales
        if eventos_especiales:
            msg += "\n⚡ <b>EVENTOS ESPECIALES (24h):</b>\n\n"
            for evento in eventos_especiales:
                msg += f"{evento}\n\n"
            msg += "━━━━━━━━━━━━━━━━━━━━\n"

        # Alertas
        if alertas:
            msg += "\n📢 <b>⚠️ ALERTAS METEOROLÓGICAS:</b>\n\n"
            for alerta in alertas:
                msg += f"{alerta}\n\n"
            # Explicación de las alertas en palabras simples (Gemini;
            # solo cuando hay alertas y el narrador devolvió texto)
            if explicacion_alertas and str(explicacion_alertas).strip():
                msg += f"{str(explicacion_alertas).strip()}\n\n"
        else:
            msg += "\n✅ <b>Sin alertas meteorológicas</b>\n"

        # Río Tempoal / inundación: dato técnico solo en este
        # ejecutivo de Protección Civil.
        if eventos_rio:
            msg += "\n🌊 <b>RÍO TEMPOAL E INUNDACIÓN "
            msg += "(Protección Civil):</b>\n\n"
            for ev in eventos_rio:
                msg += f"<b>{ev.get('titulo', '')}.</b> "
                msg += f"{ev.get('detalle', '')}\n"
                if ev.get('detalle_tecnico'):
                    msg += f"   📐 {ev['detalle_tecnico']}\n"
                msg += f"   👉 {ev.get('preparar', '')}\n\n"
            msg += "━━━━━━━━━━━━━━━━━━━━\n"

        msg += "\n━━━━━━━━━━━━━━━━━━━━\n"

        # Estadísticas
        msg += generar_estadisticas_semana(daily)

        msg += "\n━━━━━━━━━━━━━━━━━━━━\n"
        msg += "\n📡 <i>Fuente: Open-Meteo (GFS/ECMWF)"
        if ensemble:
            msg += " · Ensemble ECMWF"
        msg += "</i>\n"
        msg += "🛡️ <i>Protección Civil Tempoal</i>"

        return msg

    except Exception as e:
        logger.error(f"Error generando mensaje completo: {e}")
        return None

# ---------------------------------------------------------------------------
# Tarjeta diaria: bloques mañana / tarde / noche y conclusiones narradas
# ---------------------------------------------------------------------------

BLOQUES_DIA = [
    ("POR LA MAÑANA", "06–12 h", 6, 12),
    ("TARDE", "12–18 h", 12, 18),
    ("NOCHE", "18–00 h", 18, 24),
]


def direccion_viento_texto(grados):
    """Convierte grados (0-360) a punto cardinal en español (8 sectores)."""
    if grados is None:
        return None
    sectores = ["NORTE", "NORESTE", "ESTE", "SURESTE",
                "SUR", "SUROESTE", "OESTE", "NOROESTE"]
    idx = int(((float(grados) + 22.5) % 360) // 45)
    return sectores[idx]


def _direccion_dominante(direcciones):
    """Dirección más frecuente entre una lista de grados."""
    if not direcciones:
        return None
    sectores = [direccion_viento_texto(d) for d in direcciones]
    return max(set(sectores), key=sectores.count)


def _promedio(valores):
    """Promedio redondeado a 1 decimal, o None si no hay valores."""
    if not valores:
        return None
    return round(sum(valores) / len(valores), 1)


def resumir_bloque(datos, hora_inicio, hora_fin):
    """
    Resume un bloque horario (ej. 06-12 h) del día actual.

    Usa los datos horarios de Open-Meteo. Si el bloque no tiene datos
    horarios (por ejemplo, una corrida tardía), aproxima con el resumen
    diario para que la tarjeta nunca falle por falta de datos.
    """
    hourly = datos.get('hourly', {}) or {}
    daily = datos.get('daily', {}) or {}
    tiempos = hourly.get('time', []) or []
    hoy = (daily.get('time') or [None])[0]

    indices = []
    for i, t in enumerate(tiempos):
        try:
            dt = datetime.fromisoformat(t)
        except (ValueError, TypeError):
            continue
        if dt.strftime("%Y-%m-%d") == hoy and hora_inicio <= dt.hour < hora_fin:
            indices.append(i)

    def _vals(clave):
        arr = hourly.get(clave) or []
        return [arr[i] for i in indices
                if i < len(arr) and arr[i] is not None]

    temps = _vals('temperature_2m')
    if not temps:
        # Sin datos horarios: aproximación con el resumen diario
        maxs = daily.get('temperature_2m_max') or []
        mins = daily.get('temperature_2m_min') or []
        probs = daily.get('precipitation_probability_max') or []
        vientos = daily.get('wind_speed_10m_max') or []
        dirs = daily.get('wind_direction_10m_dominant') or []
        media = None
        if maxs and mins:
            media = round((maxs[0] + mins[0]) / 2, 1)
        return {
            'temp_media': media,
            'sensacion_media': media,
            'temp_min': round(mins[0], 1) if mins else None,
            'temp_max': round(maxs[0], 1) if maxs else None,
            'prob_max': probs[0] if probs else 0,
            # Solo el total diario de hoy: sumar hourly aquí sumaba
            # los 7 días del pronóstico (auditoría 28 dic).
            'lluvia_mm': round(
                (daily.get('precipitation_sum') or [0])[0] or 0, 1),
            'viento_dir': direccion_viento_texto(dirs[0]) if dirs else None,
            'viento_min': None,
            'viento_max': round(vientos[0], 1) if vientos else None,
            'rafaga_max': None,
            'presion_media': None,
            'nubosidad_media': None,
            'codigo': (daily.get('weather_code') or [None])[0],
            'estimado': True,
        }

    sens = _vals('apparent_temperature')
    probs = _vals('precipitation_probability')
    lluvias = _vals('precipitation')
    vientos = _vals('wind_speed_10m')
    rafagas = _vals('wind_gusts_10m')
    dirs = _vals('wind_direction_10m')
    presiones = _vals('surface_pressure')
    nubes = _vals('cloud_cover')
    codigos = _vals('weather_code')

    return {
        'temp_media': _promedio(temps),
        'sensacion_media': _promedio(sens) if sens else _promedio(temps),
        'temp_min': round(min(temps), 1),
        'temp_max': round(max(temps), 1),
        'prob_max': max(probs) if probs else 0,
        'lluvia_mm': round(sum(lluvias), 1) if lluvias else 0,
        'viento_dir': _direccion_dominante(dirs),
        'viento_min': round(min(vientos), 1) if vientos else None,
        'viento_max': round(max(vientos), 1) if vientos else None,
        'rafaga_max': round(max(rafagas), 1) if rafagas else None,
        'presion_media': round(_promedio(presiones)) if presiones else None,
        'nubosidad_media': round(_promedio(nubes)) if nubes else None,
        'codigo': max(set(codigos), key=codigos.count) if codigos else None,
        'estimado': False,
    }


def obtener_bloques_diarios(datos, ensemble=None):
    """
    Devuelve los 3 bloques del día (mañana, tarde, noche) con su resumen.

    Si se pasa el `ensemble` (dict de la Ensemble API ECMWF), cada bloque
    trae además sus estadísticas reales: 'prob_lluvia_ens' (% de miembros
    con lluvia), 'temp_media_ens' y 'temp_spread' (desviación estándar
    entre miembros). En ese caso 'prob_max' pasa a ser la probabilidad
    real del ensemble (la determinista queda en 'prob_max_det'), para
    que tarjeta, etiquetas y conclusiones hablen con un solo número.
    Sin ensemble, todo sigue como antes (heurística).
    """
    daily = datos.get('daily', {}) or {}
    lluvias_7d = daily.get('precipitation_sum') or []
    lluvia_7d = round(sum(v for v in lluvias_7d if v is not None), 1)
    hoy = (daily.get('time') or [None])[0]
    bloques = []
    for nombre, horas, inicio, fin in BLOQUES_DIA:
        resumen = resumir_bloque(datos, inicio, fin)
        resumen['nombre'] = nombre
        resumen['horas'] = horas
        # Lluvia acumulada de la semana (mm): sirve para detectar sequía
        resumen['lluvia_7d'] = lluvia_7d
        if ensemble is not None:
            ens = extraer_ensemble_bloque(ensemble, inicio, fin, hoy)
            if ens:
                resumen.update(ens)
                resumen['prob_max_det'] = resumen.get('prob_max')
                resumen['prob_max'] = ens['prob_lluvia_ens']
        bloques.append(resumen)
    return bloques


# ---------------------------------------------------------------------------
# Ensemble: probabilidades reales a partir de los miembros
# ---------------------------------------------------------------------------

# Umbral de lluvia medible (mm acumulados en el bloque). Un miembro
# "dice que llueve" si su precipitación en el bloque supera esto.
# 0.1 mm es el mínimo que registra una estación: menos que eso es
# rocío, no lluvia.
UMBRAL_LLUVIA_ENSEMBLE_MM = 0.1

# Umbral de lluvia FUERTE (mm acumulados en el bloque, 6 h). Es el
# mismo que etiqueta_bloque usa para "LLUVIAS FUERTES": 10 mm en
# 6 horas ya es lluvia seria para Tempoal.
UMBRAL_LLUVIA_FUERTE_MM = 10.0


def _claves_miembros(seccion, variable):
    """Claves '<variable>_memberNN' ordenadas (miembros perturbados)."""
    prefijo = variable + "_member"
    return sorted(k for k in (seccion or {}) if k.startswith(prefijo))


def _desviacion_estandar(valores):
    """Desviación estándar poblacional, o 0.0 si no hay dispersión."""
    if len(valores) < 2:
        return 0.0
    media = sum(valores) / len(valores)
    return (sum((v - media) ** 2 for v in valores) / len(valores)) ** 0.5


def extraer_ensemble_bloque(ensemble, hora_inicio, hora_fin, fecha_hoy):
    """
    Resume el ensemble ECMWF para un bloque horario del día actual.

    Devuelve None si no hay datos útiles (sin claves de miembro, sin
    horas del bloque o sin valores válidos).

    - prob_lluvia_ens: % de miembros cuya lluvia acumulada en el
      bloque supera UMBRAL_LLUVIA_ENSEMBLE_MM (0.1 mm).
    - prob_lluvia_fuerte_ens: % de miembros cuya lluvia acumulada
      en el bloque supera UMBRAL_LLUVIA_FUERTE_MM (10 mm). Es la
      segunda probabilidad del ensemble: distingue "lloverá seguro
      pero ligero" de "lloverá seguro y fuerte".
    - temp_media_ens: media de las temperaturas medias de bloque de
      cada miembro.
    - temp_spread: desviación estándar entre miembros de esa media
      (°C). Es la medida real de incertidumbre: poca dispersión =
      los miembros coinciden; mucha = no se ponen de acuerdo.
    - n_miembros: cuántos miembros participaron.
    """
    hourly = (ensemble or {}).get('hourly', {}) or {}
    tiempos = hourly.get('time', []) or []
    claves_temp = _claves_miembros(hourly, 'temperature_2m')
    claves_lluvia = _claves_miembros(hourly, 'precipitation')
    if not claves_temp or not claves_lluvia or not fecha_hoy:
        return None

    indices = []
    for i, t in enumerate(tiempos):
        try:
            dt = datetime.fromisoformat(t)
        except (ValueError, TypeError):
            continue
        if dt.strftime("%Y-%m-%d") == fecha_hoy \
                and hora_inicio <= dt.hour < hora_fin:
            indices.append(i)
    if not indices:
        return None

    medias_temp = []
    con_lluvia = 0
    con_fuerte = 0
    n = 0
    # Emparejar por sufijo de miembro, no por posición: si falta la
    # precipitación de un miembro, zip() cruzaba miembros distintos.
    for kt in claves_temp:
        kl = 'precipitation' + kt[len('temperature_2m'):]
        if kl not in hourly:
            continue
        arr_t = hourly.get(kt) or []
        arr_p = hourly.get(kl) or []
        temps = [arr_t[i] for i in indices
                 if i < len(arr_t) and arr_t[i] is not None]
        precs = [arr_p[i] for i in indices
                 if i < len(arr_p) and arr_p[i] is not None]
        if not temps or not precs:
            continue
        medias_temp.append(sum(temps) / len(temps))
        acumulado = sum(precs)
        if acumulado > UMBRAL_LLUVIA_ENSEMBLE_MM:
            con_lluvia += 1
        if acumulado > UMBRAL_LLUVIA_FUERTE_MM:
            con_fuerte += 1
        n += 1
    if n == 0:
        return None

    return {
        'prob_lluvia_ens': round(100 * con_lluvia / n),
        'prob_lluvia_fuerte_ens': round(100 * con_fuerte / n),
        'temp_media_ens': round(sum(medias_temp) / len(medias_temp), 1),
        'temp_spread': round(_desviacion_estandar(medias_temp), 1),
        'n_miembros': n,
    }


# Códigos WMO de tormenta eléctrica
CODIGOS_TORMENTA = {95, 96, 99}

# Códigos WMO que nombran el fenómeno por sí solos: la foto y la
# etiqueta hablan de lo mismo (niebla, llovizna o lluvia constante).
# Los chubascos (80/81/82) no están aquí: se deciden por probabilidad,
# como siempre, porque son intermitentes y no un código continuo.
CONDICION_POR_CODIGO = {
    45: "niebla",
    48: "niebla",
    51: "llovizna",
    53: "llovizna",
    55: "llovizna",
    61: "lluvia",
    63: "lluvia",
    65: "lluvia",
}


def condicion_por_codigo(codigo):
    """Condición con foto propia según el código WMO, o None."""
    return CONDICION_POR_CODIGO.get(codigo)


def condicion_bloque(resumen):
    """Condición del bloque: la ÚNICA fuente de verdad para la foto
    de la tarjeta y para la etiqueta del panel.

    Prioridad: tormenta > niebla > llovizna > lluvia > frente frío
    (viento muy fuerte) > calor extremo > chubascos > sequía (semana
    casi sin lluvia y calor) > calor > viento > nublado > soleado >
    despejado. Antes vivía en tarjeta.py como `_condicion_dia`; se
    mueve aquí para que la etiqueta use exactamente la misma
    condición que la foto, sin ciclos de importación (tarjeta.py ya
    importa de este módulo; al revés sería un ciclo).
    """
    codigo = resumen.get('codigo')
    prob = resumen.get('prob_max') or 0
    tmax = resumen.get('temp_max')
    tmedia = resumen.get('temp_media')
    vmax = resumen.get('viento_max')
    nub = resumen.get('nubosidad_media')
    lluvia_7d = resumen.get('lluvia_7d')
    if codigo in CODIGOS_TORMENTA:
        return 'tormenta'
    por_codigo = condicion_por_codigo(codigo)
    if por_codigo is not None:
        return por_codigo
    if vmax is not None and vmax >= 50:
        return 'frente_frio'
    if tmax is not None and tmax >= 40:
        return 'calor_extremo'
    if prob >= 60:
        return 'chubascos'
    if (lluvia_7d is not None and lluvia_7d < 2
            and tmax is not None and tmax >= 32):
        return 'sequia'
    if tmax is not None and tmax >= 35:
        return 'calor'
    if vmax is not None and vmax >= 30:
        return 'viento'
    # Código WMO manda sobre el descarte: 3 es nublado y 2
    # parcialmente nublado. Sin esto, un día código 3 con
    # nubosidad media <75 caía en 'despejado' (28 dic 2026:
    # tarjeta y caption dijeron despejado con código 3).
    if codigo == 3 or (nub is not None and nub >= 75):
        return 'nublado'
    if codigo == 2 or (nub is not None and nub >= 50):
        return 'parcialmente_nublado'
    if prob >= 30:
        return 'chubascos'
    if tmedia is not None and tmedia >= 28 and (nub or 100) <= 40:
        return 'soleado'
    return 'despejado'


# Etiqueta que corresponde a cada condición de foto. Como la etiqueta
# y la foto salen de la misma condición (condicion_bloque), nunca
# vuelven a contradecirse (antes la etiqueta medía la nubosidad con
# otros umbrales: 70/40/20 frente a 75 de la foto, y por eso la tarde
# decía MEDIO NUBLADO sobre una foto casi despejada).
ETIQUETA_POR_CONDICION = {
    "tormenta": "TORMENTA",
    "nublado": "NUBLADO",
    "parcialmente_nublado": "PARCIALMENTE NUBLADO",
    "despejado": "DESPEJADO",
    "soleado": "DESPEJADO",
    "chubascos": "POSIBLES LLUVIAS",
    "viento": "VIENTO FUERTE",
    "frente_frio": "VIENTO FUERTE",
    "calor": "CALUROSO",
    "calor_extremo": "CALUROSO",
    "sequia": "DESPEJADO",
}


def etiqueta_bloque(resumen):
    """Etiqueta corta del bloque, estilo MeteoAlert (ej. NORTE LIGERO).

    Describe la misma condición que la foto del panel: primero el
    fenómeno por código WMO (niebla, llovizna, lluvia constante),
    luego la lluvia fuerte y el norte, y el resto sale de la
    condición que también elige la foto (condicion_bloque).
    """
    codigo = resumen.get('codigo')
    por_codigo = condicion_por_codigo(codigo)
    if por_codigo == "niebla":
        return "NIEBLA"
    if por_codigo == "llovizna":
        return "LLOVIZNA"
    if por_codigo == "lluvia":
        return "LLUVIA"
    prob = resumen.get('prob_max') or 0
    lluvia = resumen.get('lluvia_mm') or 0
    viento_dir = resumen.get('viento_dir')
    viento_max = resumen.get('viento_max') or 0

    if lluvia >= 10 or prob >= 80:
        return "LLUVIAS FUERTES" if lluvia >= 10 else "LLUVIAS"
    if prob >= 60:
        return "POSIBLES LLUVIAS"
    if viento_dir == "NORTE":
        if viento_max >= 40:
            return "NORTE FUERTE"
        if viento_max >= 20:
            return "NORTE MODERADO"
        if viento_max >= 10:
            return "NORTE LIGERO"
    return ETIQUETA_POR_CONDICION.get(
        condicion_bloque(resumen), "PARCIALMENTE NUBLADO")


def nivel_confianza(bloques):
    """
    Nivel de confianza del pronóstico (BAJA / MEDIA / ALTA) y segmentos
    llenos de 4 para la barra de la tarjeta.

    Con ensemble (los bloques traen 'temp_spread' y 'prob_lluvia_ens'),
    la confianza es REAL: mide cuánto coinciden los miembros.
    - ALTA (4): dispersión media de temperatura ≤ 1.5 °C entre
      miembros Y en todos los bloques al menos el 80% de los miembros
      coincide en si llueve o no.
    - BAJA (2): dispersión media ≥ 3.0 °C (los miembros no se ponen
      de acuerdo en la temperatura) O en algún bloque el acuerdo sobre
      lluvia baja del 60% (casi un volado).
    - MEDIA (3): el resto.
    Los umbrales: 1.5 °C es un acuerdo estrecho para 24 h; 3 °C es
    un desacuerdo grande; 80% es consenso fuerte y 60% es casi azar.

    Sin ensemble, se usa la heurística de siempre (variación de la
    probabilidad de lluvia entre bloques + cambios de dirección del
    viento), para que la tarjeta nunca se quede sin barra.
    """
    spreads = [b.get('temp_spread') for b in bloques
               if b.get('temp_spread') is not None]
    probs_ens = [b.get('prob_lluvia_ens') for b in bloques
                 if b.get('prob_lluvia_ens') is not None]
    if spreads and probs_ens:
        spread_prom = sum(spreads) / len(spreads)
        acuerdo_min = min(max(p, 100 - p) for p in probs_ens)
        if spread_prom <= 1.5 and acuerdo_min >= 80:
            return ("ALTA", 4)
        if spread_prom >= 3.0 or acuerdo_min < 60:
            return ("BAJA", 2)
        return ("MEDIA", 3)

    # Heurística (respaldo sin ensemble): si la probabilidad de lluvia
    # varía mucho entre bloques o el viento cambia de dirección varias
    # veces en el día, el pronóstico es menos confiable (como cuando
    # MeteoAlert marca BAJA por la incertidumbre en horarios y
    # distribución de la lluvia).
    probs = [b.get('prob_max') or 0 for b in bloques]
    spread = (max(probs) - min(probs)) if probs else 0
    dirs = {b.get('viento_dir') for b in bloques if b.get('viento_dir')}
    if spread >= 60 or len(dirs) >= 3:
        return ("BAJA", 2)
    if spread <= 30 and len(dirs) <= 1:
        return ("ALTA", 4)
    return ("MEDIA", 3)


def generar_conclusiones_bloques(datos, ensemble=None):
    """
    Genera una conclusión narrada por bloque (mañana, tarde, noche),
    estilo MeteoAlert, pero inteligente: el interpretador decide qué
    aparece y con qué palabras (el viento flojo y la presión normal
    no se mencionan; la lluvia se dice con palabras decisivas según
    la probabilidad real del ensemble). Devuelve una lista de 3
    textos en HTML para Telegram.
    Con `ensemble`, las conclusiones usan la probabilidad real de lluvia.
    """
    try:
        bloques = obtener_bloques_diarios(datos, ensemble=ensemble)
        contexto = {
            'bloques': bloques,
            'daily': datos.get('daily', {}) or {},
            'confianza': nivel_confianza(bloques),
        }
        conclusiones = []
        for bloque in bloques:
            cuerpo = interpretar_bloque(bloque, contexto)
            conclusiones.append(
                f"• <b>{bloque['nombre']} ({bloque['horas']}):</b> {cuerpo}")
        return conclusiones
    except Exception as e:
        logger.error(f"Error generando conclusiones por bloque: {e}")
        return []


def _caption_tarjeta_armado(datos, ensemble=None, narrativa_dia=None,
                            eventos_rio=None):
    """
    Caption corto para la foto de la tarjeta (límite de Telegram: 1024
    caracteres). Incluye la fecha, la interpretación diaria de Gemini
    (el mismo párrafo que abre el reporte ejecutivo) y las 3
    conclusiones por bloque. Con `ensemble`, las conclusiones usan la
    probabilidad real de lluvia. Sin narrativa (Gemini falló o no hay
    llave), el caption queda como siempre: solo las viñetas.

    Si el total pasara de 1000 caracteres, se recorta la narrativa
    por palabras: las 3 viñetas mañana/tarde/noche nunca se quitan.
    """
    try:
        fecha = formatear_fecha_completa().split(" - ")[0]
        lineas = [f"📅 <b>{fecha} — TEMPOAL</b>", ""]
        narrativa = (str(narrativa_dia).strip()
                     if narrativa_dia else "")
        if narrativa:
            lineas.append(narrativa)
            lineas.append("")
        # Río crecido/inundación en palabras simples: va antes de
        # las viñetas y sobrevive al recorte por límite de Telegram.
        linea_rio = linea_publica_rio(eventos_rio)
        if linea_rio:
            lineas.append(linea_rio)
            lineas.append("")
        viñetas = generar_conclusiones_bloques(datos, ensemble=ensemble)
        lineas.extend(viñetas)
        caption = "\n".join(lineas)
        if len(caption) <= 1000:
            return caption
        # Los 3 bloques mañana/tarde/noche son OBLIGATORIOS: nunca
        # se tira una viñeta para caber (el 23 dic 2026 el recorte
        # se comió el renglón de la noche). Se recorta la narrativa
        # por palabras hasta que quepan fecha + río + 3 bloques.
        cola = (["", linea_rio] if linea_rio else []) + [""] + viñetas
        sin_narrativa = "\n".join([lineas[0]] + cola)
        if not narrativa or len(sin_narrativa) > 1000:
            # Sin narrativa (o ni así cabe): bloques solos, y si
            # aún pasa, se acorta cada viñeta conservando su nombre.
            if len(sin_narrativa) <= 1000:
                return sin_narrativa
            cortas = []
            for viñeta in viñetas:
                cortas.append(viñeta[:180].rsplit(" ", 1)[0] + "…"
                              if len(viñeta) > 180 else viñeta)
            return "\n".join([lineas[0], ""] + cortas)[:1000]
        espacio = 1000 - len("\n".join([lineas[0], "", "…"] + cola))
        texto = narrativa[:max(espacio, 0)].rsplit(" ", 1)[0].strip()
        if texto:
            texto += "…"
            return "\n".join([lineas[0], "", texto] + cola)
        return sin_narrativa
    except Exception as e:
        logger.error(f"Error generando caption de tarjeta: {e}")
        return "📅 <b>PRONÓSTICO DEL DÍA — TEMPOAL</b>"


def generar_caption_tarjeta(datos, ensemble=None, narrativa_dia=None,
                            eventos_rio=None, corroboracion=None,
                            contexto=None):
    """Caption diario verificado COMO CONJUNTO (28 dic 2026).

    La narrativa IA ya pasó sola, pero armada con las viñetas
    mañana/tarde/noche puede contradecirlas (ropa, viento, lluvia).
    Si el conjunto trae motivos nuevos contra el caption sin
    narrativa, se retira la narrativa y quedan fecha + río + los
    3 bloques deterministas.
    """
    caption = _caption_tarjeta_armado(
        datos, ensemble=ensemble, narrativa_dia=narrativa_dia,
        eventos_rio=eventos_rio)
    narrativa = (str(narrativa_dia).strip() if narrativa_dia else "")
    if not narrativa or narrativa[:40] not in caption:
        return caption
    try:
        import re as _re
        from .verificacion import contexto_desde_datos, verificar_texto
        if contexto is None:
            from .narrador import (_serie_frente,
                                   determinar_fase_frente)
            fase_info = determinar_fase_frente(datos, corroboracion)
            fase = fase_info.get("fase")
            rels = [0]
            if fase in ("futura", "en_curso"):
                rels += [1, 2]
            if fase == "pasada" or fase_info.get("residual_previo"):
                rels += [-2, -1]
            fechas = []
            serie, _d, _i = _serie_frente(datos)
            for rel in rels:
                if rel in serie:
                    d_rel, i_rel = serie[rel]
                    t_rel = d_rel.get("time") or []
                    if i_rel < len(t_rel):
                        fechas.append(t_rel[i_rel])
            contexto = contexto_desde_datos(
                datos=datos, corroboracion=corroboracion,
                fase_info=fase_info, fechas_permitidas=fechas,
                rels_default=rels)
        sin_narrativa = _caption_tarjeta_armado(
            datos, ensemble=ensemble, narrativa_dia=None,
            eventos_rio=eventos_rio)
        limpio = _re.sub(r"<[^>]+>", "", caption)
        limpio_sin = _re.sub(r"<[^>]+>", "", sin_narrativa)
        motivos = verificar_texto(limpio, contexto, max_lineas=30,
                                  max_caracteres=2000)
        motivos_sin = verificar_texto(limpio_sin, contexto,
                                      max_lineas=30,
                                      max_caracteres=2000)
        nuevos = [m for m in motivos if m not in motivos_sin]
        if nuevos:
            logger.warning(
                "Caption armado no pasó la compuerta (%s); se "
                "retira la narrativa y quedan mañana/tarde/noche",
                "; ".join(nuevos))
            return sin_narrativa
    except Exception as e:
        # Sin poder comprobar el conjunto no sale la narrativa:
        # quedan los bloques deterministas (best-effort).
        logger.warning(f"Caption: comprobación falló ({e}); se "
                       "retira la narrativa")
        return _caption_tarjeta_armado(
            datos, ensemble=ensemble, narrativa_dia=None,
            eventos_rio=eventos_rio)
    return caption


# Caption de la gráfica de Navidad (el mismo de siempre).
CAPTION_NAVIDAD_BASE = (
    "🎄 <b>¿FRÍO EN NAVIDAD?</b> Distribución de la mínima para la "
    "noche del 24 al 25 de diciembre, según el ensemble GFS "
    "(31 miembros).")


def generar_caption_navidad(distribucion, interpretacion=None, hoy=None):
    """
    Caption de la foto de la gráfica de Navidad (límite de Telegram:
    1024 caracteres; aquí se usa 1000 como margen).

    `distribucion` es el dict de distribucion_minima_navidad: el
    caption dice cuál es el rango más probable con su %, la
    probabilidad de lluvia esa noche (si hay dato) y cuántos días
    faltan para Navidad (de la fecha, no fijos). Si `interpretacion`
    trae la lectura de Gemini (1-2 líneas), se agrega al final; si
    el total pasara de 1000 caracteres, se recorta la interpretación
    (nunca el caption base).
    """
    try:
        caption = CAPTION_NAVIDAD_BASE
        dist = distribucion or {}
        mas_probable = dist.get('mas_probable')
        if mas_probable:
            etiqueta, pct = mas_probable
            caption += (f" Lo más probable: "
                        f"{frase_rango_minima(etiqueta)}.")
        prob_lluvia = dist.get('prob_lluvia')
        if prob_lluvia is not None:
            # prob_lluvia sale de precipitation_sum del 25 completo,
            # no solo de la noche 24→25: se dice así (28 dic).
            caption += (" El 25 de diciembre puede llover."
                        if prob_lluvia >= 30 else
                        " El 25 de diciembre la lluvia es poco "
                        "probable.")
        fecha_25 = dist.get('fecha')
        if fecha_25 is not None:
            hoy = hoy or obtener_hora_mexico().date()
            dias = (fecha_25 - hoy).days
            if dias > 0:
                caption += (f" A {dias} días la incertidumbre es muy "
                            "alta.")
            else:
                caption += (" La fecha ya está encima: la "
                            "incertidumbre es mucho menor.")
        texto = (str(interpretacion).strip()
                 if interpretacion else "")
        if texto:
            if len(caption) + 2 + len(texto) > 1000:
                espacio = 1000 - len(caption) - 2
                if espacio < 20:
                    return caption
                texto = texto[:espacio].rsplit(" ", 1)[0].strip() + "…"
            caption = caption + "\n\n" + texto
        return caption
    except Exception as e:
        logger.error(f"Error generando caption de Navidad: {e}")
        return CAPTION_NAVIDAD_BASE


# Caption del panorama semanal (mismo límite de Telegram: 1024
# caracteres; aquí se usa 1000 como margen, como los otros).
def generar_caption_panorama(datos_panorama, hoy=None, eventos_rio=None):
    """
    Caption corto para la foto del panorama semanal: rango de fechas
    y los 3 datos que más importan (máxima más alta, mínima más
    baja y día más lluvioso), derivados de los días del panorama.

    NO repite la narrativa semanal del texto (LA SEMANA EN TEMPOAL):
    el caption es solo el resumen de la imagen, para quien la ve en
    Telegram sin abrir el reporte completo. Si no hay días, devuelve
    el título base.
    """
    base = "📅 <b>LA SEMANA EN TEMPOAL</b>"
    try:
        dias = (datos_panorama or {}).get('dias') or []
        if not dias:
            linea_rio = linea_publica_rio(eventos_rio)
            if linea_rio:
                return base + " " + linea_rio.replace(
                    "<b>", "").replace("</b>", "")
            return base

        def _dia_txt(fecha):
            """' el miércoles 2' para un date, o '' si no hay fecha."""
            if not isinstance(fecha, date):
                return ""
            nombre = DIAS_ESP.get(fecha.strftime("%A"), "")
            return (" el " + nombre + " " + str(fecha.day)).lower()

        # Rango de fechas: "del miércoles 2 al viernes 11 de diciembre"
        inicio = dias[0].get('fecha')
        fin = dias[-1].get('fecha')
        if isinstance(inicio, date) and isinstance(fin, date):
            dia_ini = DIAS_ESP.get(inicio.strftime("%A"), "").capitalize()
            dia_fin = DIAS_ESP.get(fin.strftime("%A"), "").capitalize()
            mes_fin = MESES_ESP.get(fin.month, "").lower()
            if inicio.month == fin.month:
                rango = (f"Del {dia_ini} {inicio.day} al {dia_fin} "
                         f"{fin.day} de {mes_fin}")
            else:
                mes_ini = MESES_ESP.get(inicio.month, "").lower()
                rango = (f"Del {dia_ini} {inicio.day} de {mes_ini} al "
                         f"{dia_fin} {fin.day} de {mes_fin}")
        else:
            rango = ""
        caption = base
        if rango:
            caption += f" {rango}."
        linea_rio = linea_publica_rio(eventos_rio)
        if linea_rio:
            # Sin HTML de caption de tarjeta: aquí va como frase.
            caption += " " + linea_rio.replace("<b>", "").replace(
                "</b>", "")
        con_max = [d for d in dias if d.get('max') is not None]
        con_min = [d for d in dias if d.get('min') is not None]
        con_lluvia = [d for d in dias
                      if d.get('prob_lluvia') is not None]
        if con_max:
            d = max(con_max, key=lambda x: x['max'])
            caption += (f" La máxima más alta: {round(d['max'])} °C"
                        f"{_dia_txt(d.get('fecha'))}.")
        if con_min:
            d = min(con_min, key=lambda x: x['min'])
            caption += (f" La mínima más baja: {round(d['min'])} °C"
                        f"{_dia_txt(d.get('fecha'))}.")
        if con_lluvia:
            d = max(con_lluvia, key=lambda x: x['prob_lluvia'])
            # Con probabilidad baja en todos los días no hay «día
            # más lluvioso» que anunciar (auditoría 28 dic).
            if d['prob_lluvia'] >= 30:
                caption += (f" El día con más probabilidad de lluvia:"
                            f"{_dia_txt(d.get('fecha'))}.")
        if len(caption) <= 1000:
            return caption
        # Recortar por frases completas (nunca a media palabra).
        frases = caption.split(". ")
        recortado = frases[0]
        for frase in frases[1:]:
            if len(recortado) + 2 + len(frase) + 1 > 1000:
                break
            recortado += ". " + frase
        if not recortado.endswith("."):
            recortado += "."
        return recortado[:1000]
    except Exception as e:
        logger.error(f"Error generando caption del panorama: {e}")
        return base
