"""
Módulo para obtención de datos meteorológicos
"""

import requests
import time
from datetime import timedelta
from statistics import median

from .utils import logger, obtener_hora_mexico, validar_datos_api

# Configuración de Tempoal, Veracruz
LAT = 21.5189
LON = -98.3867
URL_API = "https://api.open-meteo.com/v1/forecast"

# Ensemble de Open-Meteo (probabilidades reales, sin llave):
# https://open-meteo.com/en/docs/ensemble-api
URL_ENSEMBLE = "https://ensemble-api.open-meteo.com/v1/ensemble"
# ECMWF IFS 0.25°: 51 corridas (50 miembros perturbados + control),
# alcance 15 días, se actualiza cada 6 h. Es el modelo que usa el
# pronóstico diario de la tarjeta.
MODELO_ENSEMBLE = "ecmwf_ifs025_ensemble"
# GFS Ensemble Seamless (NOAA GEFS): 31 corridas, alcance 35 días. Es
# el único ensemble gratuito que llega hasta Navidad cuando faltan
# más de 15 días (el ECMWF no alcanza); se usa SOLO para la gráfica
# de Navidad, no para el pronóstico diario.
MODELO_ENSEMBLE_NAVIDAD = "ncep_gefs_seamless"
# Umbral de lluvia medible en una hora/bloque (mm). Un miembro "dice
# que llueve" si su precipitación acumulada en el bloque supera esto.
UMBRAL_LLUVIA_ENSEMBLE_MM = 0.1


def _pedir_json_con_reintentos(url, params, max_reintentos, timeout,
                               descripcion):
    """
    GET con reintentos (misma pauta que obtener_datos_climaticos).

    Devuelve el dict JSON o None si todos los intentos fallaron. Nunca
    lanza excepciones: el ensemble es opcional y su fallo no debe
    tumbar el reporte.
    """
    for intento in range(1, max_reintentos + 1):
        try:
            logger.info(f"📡 {descripcion} — intento {intento}/{max_reintentos}...")
            response = requests.get(url, params=params, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except requests.Timeout:
            logger.warning(f"⏱️  Timeout en intento {intento} ({descripcion})")
        except requests.HTTPError as e:
            logger.error(f"❌ Error HTTP {e.response.status_code} ({descripcion}): {e}")
        except requests.RequestException as e:
            logger.error(f"❌ Error de conexión ({descripcion}): {e}")
        except Exception as e:
            logger.error(f"❌ Error inesperado ({descripcion}): {e}")
        if intento < max_reintentos:
            time.sleep(3)
    logger.error(f"❌ Todos los intentos fallaron ({descripcion})")
    return None


def obtener_datos_ensemble(max_reintentos=3, timeout=20):
    """
    Obtiene el ensemble ECMWF para Tempoal (hoy, por hora).

    Devuelve el dict JSON de la Ensemble API con temperatura y
    precipitación por miembro (claves *_member01 ... *_member50),
    o None si falla. Best-effort: quien llama debe seguir sin él.
    """
    logger.info("🛰️  Conectando con el ensemble ECMWF...")
    params = {
        "latitude": LAT,
        "longitude": LON,
        "hourly": ["temperature_2m", "precipitation"],
        "models": MODELO_ENSEMBLE,
        "timezone": "America/Mexico_City",
        "forecast_days": 1,
    }
    data = _pedir_json_con_reintentos(
        URL_ENSEMBLE, params, max_reintentos, timeout, "ensemble ECMWF")
    if not data:
        return None
    hourly = data.get('hourly') or {}
    if not hourly.get('time') or not any(
            k.startswith('temperature_2m_member') for k in hourly):
        logger.error("❌ Ensemble ECMWF sin datos por miembro")
        return None
    n_miembros = sum(1 for k in hourly
                     if k.startswith('temperature_2m_member'))
    logger.info(f"✅ Ensemble recibido ({n_miembros} miembros)")
    return data


def obtener_datos_ensemble_navidad(max_reintentos=3, timeout=25):
    """
    Obtiene el ensemble GFS (35 días) para la gráfica de Navidad:
    temperatura mínima diaria por miembro, más la lluvia acumulada
    del día (para la probabilidad de lluvia de la noche 24→25).

    Devuelve el dict JSON de la Ensemble API o None si falla.
    Best-effort: sin estos datos simplemente no hay gráfica.
    """
    logger.info("🛰️  Conectando con el ensemble GFS (largo plazo)...")
    params = {
        "latitude": LAT,
        "longitude": LON,
        "daily": ["temperature_2m_min", "precipitation_sum"],
        "models": MODELO_ENSEMBLE_NAVIDAD,
        "timezone": "America/Mexico_City",
        "forecast_days": 35,
    }
    data = _pedir_json_con_reintentos(
        URL_ENSEMBLE, params, max_reintentos, timeout, "ensemble GFS")
    if not data:
        return None
    daily = data.get('daily') or {}
    if not daily.get('time') or not any(
            k.startswith('temperature_2m_min_member') for k in daily):
        logger.error("❌ Ensemble GFS sin datos por miembro")
        return None
    n_miembros = sum(1 for k in daily
                     if k.startswith('temperature_2m_min_member'))
    logger.info(f"✅ Ensemble GFS recibido ({n_miembros} miembros, "
                f"{len(daily['time'])} días)")
    return data

def obtener_datos_ensemble_cumple_ariz(max_reintentos=3, timeout=25):
    """
    Ensemble GFS horario para la tarjeta especial del cumpleaños de
    Ariz (29 de diciembre). Solo se pide cuando el workflow se dispara
    en modo especial; nunca forma parte de la corrida diaria.
    """
    logger.info("🛰️  Conectando con el ensemble GFS (cumple Ariz)...")
    params = {
        "latitude": LAT,
        "longitude": LON,
        "hourly": ["temperature_2m", "apparent_temperature",
                   "precipitation", "wind_speed_10m"],
        "daily": ["temperature_2m_max", "temperature_2m_min",
                  "precipitation_sum"],
        "models": MODELO_ENSEMBLE_NAVIDAD,
        "timezone": "America/Mexico_City",
        "forecast_days": 35,
    }
    data = _pedir_json_con_reintentos(
        URL_ENSEMBLE, params, max_reintentos, timeout,
        "ensemble GFS cumple Ariz")
    if not data:
        return None
    hourly = data.get('hourly') or {}
    if not hourly.get('time') or not any(
            k.startswith('temperature_2m_member') for k in hourly):
        logger.error("❌ Ensemble GFS cumple Ariz sin datos por miembro")
        return None
    n_miembros = 1 + sum(1 for k in hourly
                         if k.startswith('temperature_2m_member'))
    logger.info(f"✅ Ensemble cumple Ariz recibido ({n_miembros} miembros)")
    return data


# Panorama semanal: 10 días desde mañana (el miércoles se publica
# junto al reporte diario). Los primeros 7 días salen del pronóstico
# determinista (el mismo modelo del reporte diario) y los días 8-10
# del ensemble GFS (31 miembros, 35 días de alcance), que es el
# único que llega tan lejos y además da probabilidades reales de
# lluvia. Si el ensemble falla, el panorama sale con 7 días; si
# todo falla, devuelve None (el reporte diario sigue igual).
DIAS_PANORAMA = 10
DIAS_PANORAMA_DETERMINISTA = 7
# Miembros GFS que se usan para resumir cada día 8-10: la mediana
# de los miembros es más honesta que el control solo.
UMBRAL_LLUVIA_PANORAMA_MM = 0.1


def _indice_por_fecha(tiempos, fecha):
    """Índice de una fecha (date) en la lista 'time' de la API, o None."""
    if not tiempos or fecha is None:
        return None
    objetivo = fecha.isoformat()
    for i, t in enumerate(tiempos):
        if str(t)[:10] == objetivo:
            return i
    return None


def _valores_miembros_diarios(daily, variable, indice):
    """
    Valores de una variable diaria en un índice: el control (clave
    sin sufijo) más los miembros perturbados que tengan dato. Misma
    idea que en grafica_navidad, aquí para resumir los días 8-10
    del panorama con el ensemble GFS.
    """
    valores = []
    prefijo = variable + "_member"
    claves = [variable] + sorted(
        k for k in (daily or {}) if k.startswith(prefijo))
    for clave in claves:
        arr = daily.get(clave) or []
        if indice < len(arr) and arr[indice] is not None:
            valores.append(arr[indice])
    return valores


def _mediana(valores):
    """Mediana redondeada a 1 decimal, o None si no hay valores."""
    if not valores:
        return None
    return round(float(median(valores)), 1)


def _direccion_mas_frecuente(valores):
    """Dirección dominante (grados) entre los miembros, o None."""
    if not valores:
        return None
    # El modo por sectores de 45° (la dirección exacta varía entre
    # miembros; lo que importa es el punto cardinal dominante).
    sectores = [int(((float(v) + 22.5) % 360) // 45) for v in valores]
    mas = max(set(sectores), key=sectores.count)
    return mas * 45.0


def _dia_panorama(fecha, max_temp=None, min_temp=None, codigo=None,
                  prob_lluvia=None, viento_max=None, viento_dir=None,
                  presion=None, presion_max=None, presion_min=None,
                  fuente=None):
    """Un día del panorama con la forma que dibuja panorama_semanal."""
    return {
        'fecha': fecha,
        'max': max_temp,
        'min': min_temp,
        'codigo': codigo,
        'prob_lluvia': prob_lluvia,
        'viento_max': viento_max,
        'viento_dir': viento_dir,
        'presion': presion,
        'presion_max': presion_max,
        'presion_min': presion_min,
        'fuente': fuente,
    }


def obtener_datos_panorama(max_reintentos=3, timeout=20, hoy=None):
    """
    Datos para el panorama semanal: 10 días desde mañana.

    - Días 1-7 (determinista): máxima/mínima, weather_code,
      probabilidad máxima de lluvia, viento máximo con su dirección
      dominante y presión máxima/mínima (y media como respaldo),
      del endpoint determinista (forecast_days=8, se salta el día
      de hoy).
    - Días 8-10 (ensemble GFS): mediana de los miembros para
      máxima/mínima, viento y presión; probabilidad de lluvia = %
      de miembros con precipitación_sum > 0.1 mm ese día; dirección
      dominante por sectores. Sin weather_code: el cielo de esos
      días se deriva de la probabilidad de lluvia al dibujar.

    Si el ensemble falla, el panorama sale con 7 días. Si el
    determinista falla, los días que cubra el GFS se toman de ahí.
    Si todo falla (o ningún día tiene dato), devuelve None.
    Best-effort: quien llama debe seguir sin él.
    """
    hoy = hoy or obtener_hora_mexico().date()
    manana = hoy + timedelta(days=1)
    fechas = [manana + timedelta(days=i) for i in range(DIAS_PANORAMA)]

    # 1. Determinista (días 1-7): forecast_days=8 cubre hoy + 7 días.
    logger.info("🛰️  Conectando con el pronóstico determinista "
                "(panorama)...")
    params_det = {
        "latitude": LAT,
        "longitude": LON,
        "daily": [
            "temperature_2m_max",
            "temperature_2m_min",
            "weather_code",
            "precipitation_probability_max",
            "wind_speed_10m_max",
            "wind_direction_10m_dominant",
            "surface_pressure_mean",
            "surface_pressure_max",
            "surface_pressure_min",
        ],
        "timezone": "America/Mexico_City",
        "forecast_days": DIAS_PANORAMA_DETERMINISTA + 1,
    }
    det = _pedir_json_con_reintentos(
        URL_API, params_det, max_reintentos, timeout,
        "panorama determinista")
    daily_det = (det or {}).get('daily') or {}

    # 2. Ensemble GFS (días 8-10): forecast_days=11 cubre hoy + 10.
    logger.info("🛰️  Conectando con el ensemble GFS (panorama)...")
    params_gfs = {
        "latitude": LAT,
        "longitude": LON,
        "daily": [
            "temperature_2m_max",
            "temperature_2m_min",
            "precipitation_sum",
            "wind_speed_10m_max",
            "wind_direction_10m_dominant",
            "surface_pressure_mean",
            "surface_pressure_max",
            "surface_pressure_min",
        ],
        "models": MODELO_ENSEMBLE_NAVIDAD,
        "timezone": "America/Mexico_City",
        "forecast_days": DIAS_PANORAMA + 1,
    }
    gfs = _pedir_json_con_reintentos(
        URL_ENSEMBLE, params_gfs, max_reintentos, timeout,
        "panorama GFS")
    daily_gfs = (gfs or {}).get('daily') or {}

    def _valor(daily, clave, indice):
        arr = daily.get(clave) or []
        if indice is None or indice >= len(arr):
            return None
        return arr[indice]

    dias = []
    for i, fecha in enumerate(fechas):
        dia = None
        # Días 1-7: determinista; si un día no trae dato, se
        # intenta con el GFS antes de dejarlo en blanco.
        if i < DIAS_PANORAMA_DETERMINISTA:
            idx = _indice_por_fecha(daily_det.get('time'), fecha)
            if idx is not None:
                dia = _dia_panorama(
                    fecha,
                    max_temp=_valor(daily_det, 'temperature_2m_max', idx),
                    min_temp=_valor(daily_det, 'temperature_2m_min', idx),
                    codigo=_valor(daily_det, 'weather_code', idx),
                    prob_lluvia=_valor(
                        daily_det, 'precipitation_probability_max', idx),
                    viento_max=_valor(
                        daily_det, 'wind_speed_10m_max', idx),
                    viento_dir=_valor(
                        daily_det, 'wind_direction_10m_dominant', idx),
                    presion=_valor(
                        daily_det, 'surface_pressure_mean', idx),
                    presion_max=_valor(
                        daily_det, 'surface_pressure_max', idx),
                    presion_min=_valor(
                        daily_det, 'surface_pressure_min', idx),
                    fuente='det')
        if dia is None or dia.get('max') is None:
            # Días 8-10 (o respaldo si el determinista no trajo el
            # día): resumen del ensemble GFS por miembros.
            idx = _indice_por_fecha(daily_gfs.get('time'), fecha)
            if idx is not None:
                lluvias = _valores_miembros_diarios(
                    daily_gfs, 'precipitation_sum', idx)
                prob = None
                if lluvias:
                    prob = round(
                        100 * sum(1 for v in lluvias
                                  if v > UMBRAL_LLUVIA_PANORAMA_MM)
                        / len(lluvias))
                dia = _dia_panorama(
                    fecha,
                    max_temp=_mediana(_valores_miembros_diarios(
                        daily_gfs, 'temperature_2m_max', idx)),
                    min_temp=_mediana(_valores_miembros_diarios(
                        daily_gfs, 'temperature_2m_min', idx)),
                    codigo=None,
                    prob_lluvia=prob,
                    viento_max=_mediana(_valores_miembros_diarios(
                        daily_gfs, 'wind_speed_10m_max', idx)),
                    viento_dir=_direccion_mas_frecuente(
                        _valores_miembros_diarios(
                            daily_gfs, 'wind_direction_10m_dominant', idx)),
                    presion=_mediana(_valores_miembros_diarios(
                        daily_gfs, 'surface_pressure_mean', idx)),
                    presion_max=_mediana(_valores_miembros_diarios(
                        daily_gfs, 'surface_pressure_max', idx)),
                    presion_min=_mediana(_valores_miembros_diarios(
                        daily_gfs, 'surface_pressure_min', idx)),
                    fuente='gfs')
        if dia is None:
            # Sin dato de ningún modelo: el día queda en blanco
            # (la imagen muestra "—", nunca se inventa nada).
            dia = _dia_panorama(fecha)
        dias.append(dia)

    # Días finales sin ningún dato (p. ej. los 3 del GFS cuando el
    # ensemble falla) se recortan: el panorama sale con 7 días, no
    # con columnas en blanco. Un día sin datos en medio se conserva
    # (la imagen muestra "—" en sus celdas).
    while dias and all(dias[-1].get(k) is None for k in
                       ('max', 'min', 'prob_lluvia', 'viento_max',
                        'presion')):
        dias.pop()

    # Si ningún día tiene ni una temperatura, no hay panorama.
    if not dias or not any(d.get('max') is not None
                           or d.get('min') is not None for d in dias):
        logger.error("❌ Panorama sin datos útiles")
        return None
    n_det = sum(1 for d in dias if d.get('fuente') == 'det')
    n_gfs = sum(1 for d in dias if d.get('fuente') == 'gfs')
    logger.info(f"✅ Panorama recibido ({len(dias)} días: "
                f"{n_det} deterministas, {n_gfs} GFS)")
    return {'dias': dias}


def _separar_dias_previos(data):
    """
    Separa antier/ayer de la respuesta con past_days=2.

    Open-Meteo antepone el pasado a daily y hourly; si se dejara
    así, daily[0] dejaría de ser hoy y se romperían tarjeta,
    bloques, alertas y panorama. Aquí el pasado se mueve a
    data['daily_previos'] (solo lo usa la fase del frente) y
    daily/hourly quedan desde hoy, como siempre. La fecha de hoy
    sale de current.time y todo se corta por fecha, no por índice
    fijo: si la API no trae pasado, no se toca nada.
    """
    try:
        hoy = ((data.get('current') or {}).get('time') or '')[:10]
        daily = data.get('daily') or {}
        tiempos = list(daily.get('time') or [])
        if not hoy or hoy not in tiempos or tiempos[0] >= hoy:
            return data
        idx = tiempos.index(hoy)
        data['daily_previos'] = {
            k: (v[:idx] if isinstance(v, list) else v)
            for k, v in daily.items()}
        data['daily'] = {
            k: (v[idx:] if isinstance(v, list) else v)
            for k, v in daily.items()}
        hourly = data.get('hourly') or {}
        horas = list(hourly.get('time') or [])
        corte = next((i for i, t in enumerate(horas)
                      if str(t)[:10] >= hoy), len(horas))
        if corte:
            data['hourly'] = {
                k: (v[corte:] if isinstance(v, list) else v)
                for k, v in hourly.items()}
    except Exception as e:
        logger.warning(f"No se pudieron separar días previos: {e}")
    return data


def obtener_datos_climaticos(max_reintentos=3, timeout=20):
    """
    Obtiene datos meteorológicos de Open-Meteo con reintentos automáticos
    
    Args:
        max_reintentos: Número máximo de intentos
        timeout: Timeout en segundos para la petición
        
    Returns:
        dict: Datos meteorológicos o None si falla
    """
    logger.info("🛰️  Conectando con satélites meteorológicos...")
    
    params = {
        "latitude": LAT,
        "longitude": LON,
        "hourly": [
            "temperature_2m",
            "relative_humidity_2m",
            "apparent_temperature",
            "precipitation_probability",
            "precipitation",
            "weather_code",
            "wind_speed_10m",
            "wind_direction_10m",
            "wind_gusts_10m",
            "surface_pressure",
            "cloud_cover",
            "uv_index"
        ],
        "daily": [
            "weather_code",
            "temperature_2m_max",
            "temperature_2m_min",
            "apparent_temperature_max",
            "apparent_temperature_min",
            "sunrise",
            "sunset",
            "uv_index_max",
            "precipitation_sum",
            "precipitation_probability_max",
            "wind_speed_10m_max",
            "wind_gusts_10m_max",
            "wind_direction_10m_dominant"
        ],
        "current": [
            "temperature_2m",
            "relative_humidity_2m",
            "apparent_temperature",
            "weather_code",
            "wind_speed_10m"
        ],
        "timezone": "America/Mexico_City",
        # Antier y ayer para la fase del frente; _separar_dias_previos
        # los aparta y daily[0] sigue siendo hoy en todo el sistema.
        "past_days": 2,
        "forecast_days": 7
    }
    
    for intento in range(1, max_reintentos + 1):
        try:
            logger.info(f"📡 Intento {intento}/{max_reintentos}...")
            
            response = requests.get(URL_API, params=params, timeout=timeout)
            response.raise_for_status()
            
            data = response.json()
            
            # Validar datos
            campos_requeridos = ['current', 'hourly', 'daily']
            if not validar_datos_api(data, campos_requeridos):
                raise ValueError("Datos incompletos en la respuesta")
            data = _separar_dias_previos(data)
            fecha_actual = ((data.get('current') or {}).get('time')
                            or '')[:10]
            fecha_daily = ((data.get('daily') or {}).get('time')
                           or [None])[0]
            if fecha_actual and fecha_daily and \
                    fecha_actual != fecha_daily:
                raise ValueError(
                    f"Fecha inconsistente: current {fecha_actual} "
                    f"vs daily {fecha_daily}")
            
            logger.info("✅ Datos meteorológicos recibidos correctamente")
            logger.info(f"   📊 Pronóstico para {len(data['daily']['time'])} días")
            logger.info(f"   🕐 Datos horarios: {len(data['hourly']['time'])} horas")
            
            return data
            
        except requests.Timeout:
            logger.warning(f"⏱️  Timeout en intento {intento}")
            if intento < max_reintentos:
                time.sleep(3)
                
        except requests.HTTPError as e:
            logger.error(f"❌ Error HTTP {e.response.status_code}: {e}")
            if intento < max_reintentos:
                time.sleep(3)
                
        except requests.RequestException as e:
            logger.error(f"❌ Error de conexión: {e}")
            if intento < max_reintentos:
                time.sleep(3)
                
        except ValueError as e:
            logger.error(f"❌ Error validando datos: {e}")
            if intento < max_reintentos:
                time.sleep(3)
            
        except Exception as e:
            logger.error(f"❌ Error inesperado: {e}")
            if intento < max_reintentos:
                time.sleep(3)
    
    logger.error("❌ Todos los intentos de obtener datos fallaron")
    return None

def obtener_condiciones_actuales(data):
    """Extrae las condiciones meteorológicas actuales"""
    try:
        current = data['current']
        return {
            'temperatura': current.get('temperature_2m', 0),
            'sensacion': current.get('apparent_temperature', 0),
            'humedad': current.get('relative_humidity_2m', 0),
            'viento': current.get('wind_speed_10m', 0),
            'codigo_clima': current.get('weather_code', 0)
        }
    except Exception as e:
        logger.error(f"Error extrayendo condiciones actuales: {e}")
        return None