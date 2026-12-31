"""
Narrador con Gemini (API gratuita de Google AI Studio) y respaldo
con Groq (API gratuita, sin tarjeta).

Escribe las partes narradas del reporte: el panorama semanal
("LA SEMANA EN TEMPOAL"), la actualización del día, la lectura de
la gráfica de frío de Navidad y la explicación de las alertas en
palabras simples. Todo es opcional y best-effort: sin llave, sin red
o si la respuesta no pasa la validación, el reporte sigue igual sin
esa parte (nunca tumba el reporte ni el envío).

La llave de Gemini (GEMINI_API_KEY) se guarda como secreto de
GitHub; sin tarjeta no hay manera de que genere un cobro. El
respaldo es Groq (GROQ_API_KEY, también secreto, también gratis y
sin tarjeta): si Gemini no responde por saturación o cuota, se
intenta una vez con Groq (modelo openai/gpt-oss-120b). El modelo
solo recibe los números del pronóstico que ya baja Open-Meteo (más
el resumen del ensemble); no recibe datos personales ni secretos.
"""

import os
import re
import time
import unicodedata
from datetime import datetime, timedelta

import requests

from .grafica_navidad import frase_rango_minima
from .utils import (logger, DIAS_ESP, obtener_hora_mexico,
                    redactar_secretos)
from .verificacion import (
    aviso_smn_leido, contexto_desde_alertas, contexto_desde_datos,
    fase_contradice_texto as _fase_contradice_texto,
    motivos_basura,
    normalizar as _normalizar_verificacion,
    prompt_correccion, verificar_texto)

# Gemini 3.5 Flash-Lite: capa gratuita de Google AI Studio (sin
# tarjeta; el bot hace hasta 4 llamadas al día, una por sección
# narrada). Antes el principal era gemini-3.8-flash, pero en todas
# las corridas en vivo falló por saturación (503) o por cuota (429)
# y siempre respondió el ligero, así que el ligero es ahora el
# principal y 3.8 Flash sale de la cadena. El 2.5 Flash quedó fuera
# antes: Google lo limitó a quienes ya lo usaban (HTTP 404 con
# llaves nuevas).
MODELO_GEMINI = "gemini-3.5-flash-lite"
URL_GEMINI = ("https://generativelanguage.googleapis.com/v1beta/models/"
              "{modelo}:generateContent")

# Respaldo: Groq (plan gratuito, sin tarjeta), API compatible con
# OpenAI. Si Gemini no responde, se intenta una vez con
# openai/gpt-oss-120b (el modelo gratuito insignia de Groq;
# llama-3.3-70b-versatile salió del plan gratuito el 2026-08-16,
# no usarlo). Límites gratuitos: 30 RPM, 1.000 peticiones/día,
# 8.000 TPM; el bot hace 4 llamadas al día.
MODELO_GROQ = "openai/gpt-oss-120b"
URL_GROQ = "https://api.groq.com/openai/v1/chat/completions"

# Límites de la validación: la sección es corta (3-4 líneas).
MAX_LINEAS_NARRATIVA = 5
MAX_CARACTERES_NARRATIVA = 700

# Meses en español para reconocer fechas "N de <mes>" en la narrativa.
_MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5,
    "junio": 6, "julio": 7, "agosto": 8, "septiembre": 9,
    "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}
_PATRON_FECHA = re.compile(
    r"(\d{1,2})\s+de\s+(" + "|".join(_MESES) + r")")
_PATRON_ANO = re.compile(r"20\d\d")

# Etiqueta corta del código WMO para el prompt (lo que ve el modelo).
_ETIQUETAS_CODIGO = {
    0: "despejado", 1: "mayormente despejado",
    2: "parcialmente nublado", 3: "nublado",
    45: "niebla", 48: "niebla",
    51: "llovizna", 53: "llovizna", 55: "llovizna",
    61: "lluvia ligera", 63: "lluvia", 65: "lluvia intensa",
    71: "nieve", 73: "nieve", 75: "nieve",
    80: "chubascos", 81: "chubascos", 82: "chubascos fuertes",
    95: "tormenta", 96: "tormenta con granizo",
    99: "tormenta con granizo",
}


def _sin_acentos(texto):
    """Quita acentos para comparar variantes (récord/record)."""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto
                   if not unicodedata.combining(c))


def _etiqueta_codigo(codigo):
    """Palabra corta del código WMO (o 'variable' si no se conoce)."""
    try:
        return _ETIQUETAS_CODIGO.get(int(codigo), "variable")
    except (TypeError, ValueError):
        return "variable"


def _num(valor, defecto=0):
    """Número o el defecto si falta / no es número."""
    try:
        return float(valor)
    except (TypeError, ValueError):
        return defecto


def construir_prompt(daily, ensemble_resumen=None,
                     corroboracion=None):
    """
    Arma el prompt para Gemini (pura): los 7 días del pronóstico
    en forma compacta + las instrucciones de redacción.

    `daily` es el dict `daily` de Open-Meteo. `ensemble_resumen` es
    el dict de resumen_ensemble_hoy (opcional).
    """
    daily = daily or {}
    tiempos = daily.get('time') or []
    tmax = daily.get('temperature_2m_max') or []
    tmin = daily.get('temperature_2m_min') or []
    lluvias = daily.get('precipitation_sum') or []
    probs = daily.get('precipitation_probability_max') or []
    codigos = daily.get('weather_code') or []

    lineas = ["Datos del pronóstico de 7 días para Tempoal, Veracruz "
              "(Open-Meteo, modelos GFS/ECMWF):"]
    for i, fecha in enumerate(tiempos[:7]):
        try:
            dt = datetime.strptime(fecha, "%Y-%m-%d")
            dia = DIAS_ESP.get(dt.strftime("%A"), "DÍA")
            fecha_corta = dt.strftime("%d/%m")
        except (ValueError, TypeError):
            dia, fecha_corta = "DÍA", str(fecha)
        lineas.append(
            f"- {dia} {fecha_corta}: mín {round(_num(tmin[i] if i < len(tmin) else 0))}°"
            f" – máx {round(_num(tmax[i] if i < len(tmax) else 0))}°C,"
            f" lluvia {round(_num(lluvias[i] if i < len(lluvias) else 0), 1)} mm,"
            f" prob. lluvia {round(_num(probs[i] if i < len(probs) else 0))}%,"
            f" {_etiqueta_codigo(codigos[i] if i < len(codigos) else None)}")

    if ensemble_resumen:
        probs_bloque = ensemble_resumen.get('prob_lluvia') or {}
        partes = []
        for nombre in ("POR LA MAÑANA", "TARDE", "NOCHE"):
            p = probs_bloque.get(nombre)
            if p is not None:
                partes.append(f"{nombre.lower()} {round(_num(p))}%")
        confianza = ensemble_resumen.get('confianza')
        if partes or confianza:
            detalle = ", ".join(partes)
            lineas.append("Hoy (ensemble ECMWF, probabilidad real de "
                          f"lluvia: {detalle or 'sin datos'}"
                          + (f"; confianza {confianza}"
                             if confianza else "") + ").")

    # Fase en la semana: una caída futura se anuncia como cambio
    # que viene ese día; el aire residual solo va DESPUÉS de la
    # caída, nunca antes (misma clase de error que el 22 dic).
    # Si el SMN confirma el frente en la región hoy y ya sopla
    # fuerte en Tempoal, está entrando HOY aunque la caída fuerte
    # de máxima sea mañana (web 23 dic 2026): el panorama tampoco
    # puede decir «viene en camino».
    fase_semana = determinar_fase_frente(
        {'daily': daily}, corroboracion).get('fase')
    if fase_semana == 'en_curso':
        lineas.append(
            "- Ojo: el frente está entrando HOY en Tempoal (SMN lo "
            "confirma en la región y ya hay viento fuerte local); "
            "mañana es el frío más fuerte. Nunca digas que viene "
            "en camino, que el cambio empieza mañana ni que ya "
            "pasó o dejó aire frío.")
    else:
        for i in range(1, min(7, len(tiempos))):
            if i < len(tmax) and tmax[i] is not None and tmax[i - 1] is not None:
                if _num(tmax[i - 1]) - _num(tmax[i]) >= 5:
                    lineas.append(
                        "- Ojo: la caída fuerte de temperatura llega el "
                        f"día {i + 1} de la lista. Antes de ese día el "
                        "frente viene en camino; nunca digas que ya pasó "
                        "o que dejó aire frío antes de la caída. El aire "
                        "frío residual se menciona solo después.")
                    break

    if corroboracion and corroboracion.get('frente_numero'):
        lineas.append(
            "- Fuente oficial SMN (CONAGUA): frente frío número "
            f"{corroboracion['frente_numero']} confirmado"
            + (f", aviso {corroboracion['numero_aviso']}"
               if corroboracion.get('numero_aviso') else "")
            + ". Si lo mencionas, usa ese número exacto y respeta "
            "el día de la caída de la lista.")
    elif corroboracion and not aviso_smn_leido(corroboracion):
        lineas.append(
            "- No se pudo leer el aviso del SMN/CONAGUA en esta "
            "corrida (solo hay pronóstico municipal): no pongas "
            "número de frente ni digas que el aviso no confirma "
            "frente; descríbelo en palabras según los datos.")
    elif corroboracion:
        lineas.append(
            "- Fuente oficial SMN (CONAGUA): el aviso vigente no "
            "confirma un frente frío numerado; no llames frente "
            "frío a ningún descenso, descríbelo en palabras.")
    else:
        lineas.append(
            "- Sin corroboración del SMN/CONAGUA en esta corrida: "
            "no pongas número de frente.")
    municipal = (corroboracion or {}).get('municipal') or {}
    for fecha in sorted(municipal)[:4]:
        m = municipal[fecha]
        lineas.append(
            f"- SMN municipal Tempoal {fecha}: máxima "
            f"{m.get('tmax')}°, mínima {m.get('tmin')}°, lluvia "
            f"{m.get('prec')} mm (prob. {m.get('probprec')}%), "
            f"ráfagas {m.get('rafagas')} km/h, {m.get('desciel')}.")
    lineas.append("")
    lineas.append(
        "Eres el meteorólogo de Protección Civil de Tempoal. Escribe "
        "3 o 4 líneas cortas en español, con tono serio y amigable, "
        "como un pronóstico narrado de la semana. Usa SOLO los datos "
        "de arriba: no inventes fechas, frentes con nombre, ni "
        "récords. Si un fenómeno no aparece en los datos de arriba, "
        "no lo menciones. Si un día no tiene nada notable, no lo "
        "menciones. No saludes ni te presentes, solo el panorama.")
    return "\n".join(lineas)


# La fase de frente y la compuerta de afirmaciones viven en
# src/verificacion.py (datos locales + SMN/CONAGUA). Aquí se
# re-exporta _fase_contradice_texto por compatibilidad.

def validar_narrativa(texto, fechas_ventana, publico=True,
                      fase_frente=None, residual_previo=False,
                      contexto=None):
    """
    Valida la narrativa de Gemini (pura): True si se puede publicar.

    Reglas: texto no vacío; 1 a 5 líneas; 700 caracteres máximo;
    sin años (20XX); sin "récord" ni "históric" en ninguna variante;
    sin fechas "N de <mes>" fuera de la ventana de 7 días
    (`fechas_ventana` es la lista de `daily['time']`, YYYY-MM-DD).
    Si una fecha no se puede verificar, se rechaza.
    """
    try:
        if contexto is not None:
            return not verificar_texto(texto, contexto,
                                       publico=publico)
        if not texto or not str(texto).strip():
            return False
        texto = str(texto).strip()
        lineas = [l for l in texto.splitlines() if l.strip()]
        if not 1 <= len(lineas) <= MAX_LINEAS_NARRATIVA:
            return False
        if len(texto) > MAX_CARACTERES_NARRATIVA:
            return False
        normalizado = _sin_acentos(texto.lower())
        if _PATRON_ANO.search(normalizado):
            return False
        if "record" in normalizado or "historic" in normalizado:
            return False
        # Texto para el público: prohibidos los tecnicismos con
        # número (corrección de Genaro 2026-12-15). El viento y la
        # presión se interpretan en palabras, no se listan.
        if motivos_basura(texto):
            return False
        if re.search(r"\bgfs\b|\becmwf\b|open[- ]?meteo|"
                     r"inteligencia artificial|como (una )?ia\b|"
                     r"\bensemble\b", normalizado):
            return False
        if publico and re.search(
                r"km/h|hpa|\bmb\b|\bmm\b|%|presion|https?://|www\.|"
                r"rafagas? de \d|viento de \d|"
                r"kilometros? por hora|milimetros?|por ciento|"
                r"porcentajes?|hectopascales?|milibares?|"
                r"\bmodelos?\b|"
                r"\b[a-z0-9-]+\.(com|mx|gob|org|net|io)\b",
                normalizado):
            return False
        if publico and _fase_contradice_texto(
                normalizado, fase_frente, residual_previo):
            return False
        ventana = set()
        for fecha in (fechas_ventana or []):
            try:
                dt = datetime.strptime(fecha, "%Y-%m-%d")
                ventana.add((dt.day, dt.month))
            except (ValueError, TypeError):
                continue
        for coincidencia in _PATRON_FECHA.finditer(normalizado):
            dia = int(coincidencia.group(1))
            mes = _MESES[coincidencia.group(2)]
            if (dia, mes) not in ventana:
                return False
        return True
    except Exception:
        return False


def resumen_ensemble_hoy(bloques):
    """
    Resumen del ensemble de hoy para el prompt (pura).

    Recibe el resultado de `obtener_bloques_diarios` (lista de 3
    bloques) y devuelve {'prob_lluvia': {nombre: %}, 'confianza': ...}
    con la probabilidad real de lluvia por bloque y la confianza
    (ALTA/MEDIA/BAJA). Sin datos, devuelve un dict vacío.
    """
    try:
        if not bloques:
            return {}
        probs = {}
        for bloque in bloques:
            nombre = (bloque.get('nombre') or '').upper()
            if not nombre:
                continue
            prob = bloque.get('prob_lluvia_ens')
            if prob is None:
                prob = bloque.get('prob_max')
            if prob is not None:
                probs[nombre] = round(_num(prob))
        confianza = None
        try:
            from .formato import nivel_confianza
            confianza = nivel_confianza(bloques)[0]
        except Exception:
            confianza = None
        resumen = {'prob_lluvia': probs}
        if confianza:
            resumen['confianza'] = confianza
        return resumen
    except Exception:
        return {}


def _resumen_ensemble_crudo(daily, ensemble):
    """Resumen de hoy a partir del dict crudo del ensemble ECMWF."""
    from .formato import extraer_ensemble_bloque
    hoy = ((daily or {}).get('time') or [None])[0]
    bloques = []
    for nombre, inicio, fin in (("POR LA MAÑANA", 6, 12),
                                ("TARDE", 12, 18),
                                ("NOCHE", 18, 24)):
        ens = extraer_ensemble_bloque(ensemble, inicio, fin, hoy)
        if ens:
            bloques.append({
                'nombre': nombre,
                'temp_spread': ens.get('temp_spread'),
                'prob_lluvia_ens': ens.get('prob_lluvia_ens'),
            })
    if not bloques:
        return None
    resumen = resumen_ensemble_hoy(bloques)
    return resumen or None


def _extraer_texto_gemini(data):
    """Saca el texto de candidates[0].content.parts[0].text (o None).

    finishReason distinto de STOP (MAX_TOKENS, SAFETY, etc.) es
    texto truncado/bloqueado: no se publica a medias (28 dic).
    """
    try:
        if (data or {}).get('promptFeedback', {}).get('blockReason'):
            return None
        candidatos = (data or {}).get('candidates') or []
        if not candidatos:
            return None
        razon = candidatos[0].get('finishReason')
        if razon and razon != 'STOP':
            logger.warning(f"🤖 Gemini: finishReason {razon}, "
                           "texto truncado, se descarta")
            return None
        partes = (candidatos[0].get('content') or {}).get('parts') or []
        textos = [p.get('text') for p in partes
                  if isinstance(p, dict) and p.get('text')]
        texto = "\n".join(textos).strip()
        return texto or None
    except Exception:
        return None


def _extraer_texto_groq(data):
    """Saca el texto de choices[0].message.content (o None).

    finish_reason length/content_filter es texto truncado: no se
    publica a medias (auditoría 28 dic 2026).
    """
    try:
        opciones = (data or {}).get('choices') or []
        if not opciones:
            return None
        razon = opciones[0].get('finish_reason')
        if razon and razon != 'stop':
            logger.warning(f"🤖 Groq: finish_reason {razon}, "
                           "texto truncado, se descarta")
            return None
        mensaje = (opciones[0].get('message') or {})
        texto = (mensaje.get('content') or "").strip()
        return texto or None
    except Exception:
        return None


def llamar_groq(prompt, api_key, modelo=MODELO_GROQ, etiqueta="Groq"):
    """
    Una llamada a Groq (best-effort, nunca lanza excepciones).

    Devuelve el texto crudo de la respuesta o None. Sin llave no hay
    llamada de red. Hasta dos intentos ante fallos transitorios, 20 s por
    intento. La llave
    viaja en el header Authorization: Bearer (el patrón de la API
    compatible con OpenAI) y nunca se registra en el log.
    """
    llave = (api_key or "").strip()
    if not llave:
        return None
    headers = {"Content-Type": "application/json",
               "Authorization": "Bearer " + llave}
    cuerpo = {
        "model": modelo,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.5,
        "max_tokens": 300,
    }
    # Generar texto es idempotente (nada se publica aquí): ante un
    # 429/5xx/timeout se reintenta una vez, igual que Gemini. Sin
    # esto, Groq caído un instante dejaba el texto sin respaldo.
    for intento in range(1, 3):
        try:
            logger.info(f"🤖 {etiqueta}: pidiendo a Groq ({modelo})...")
            respuesta = requests.post(URL_GROQ, headers=headers,
                                      json=cuerpo, timeout=20)
            respuesta.raise_for_status()
            texto = _extraer_texto_groq(respuesta.json())
            if not texto:
                logger.warning(f"🤖 {etiqueta}: Groq respondió sin texto")
                return None
            return texto.strip()
        except requests.HTTPError as e:
            codigo = (e.response.status_code
                      if e.response is not None else "?")
            mensaje = ""
            try:
                mensaje = (e.response.json()
                           .get("error", {}).get("message", ""))
            except Exception:
                mensaje = ""
            mensaje = redactar_secretos(mensaje, llave)[:200]
            if codigo in (429, 500, 502, 503, 504) and intento < 2:
                logger.warning(f"🤖 {etiqueta}: Groq error HTTP "
                               f"{codigo} ({mensaje}), reintentando...")
                time.sleep(5)
                continue
            logger.warning(f"🤖 {etiqueta}: Groq error HTTP {codigo} "
                           f"({mensaje}), se omite")
            return None
        except requests.Timeout:
            logger.warning(f"🤖 {etiqueta}: timeout con Groq")
            if intento < 2:
                time.sleep(2)
                continue
            return None
        except requests.RequestException as e:
            logger.warning(f"🤖 {etiqueta}: error de red con Groq "
                           f"({redactar_secretos(e, llave)})")
            if intento < 2:
                time.sleep(2)
                continue
            return None
        except Exception as e:
            logger.warning(f"🤖 {etiqueta}: error inesperado con Groq "
                           f"({redactar_secretos(e, llave)})")
            return None
    return None


def llamar_gemini(prompt, api_key, modelo=MODELO_GEMINI,
                  etiqueta="Gemini", groq_api_key=None):
    """
    Una llamada a Gemini (best-effort, nunca lanza excepciones).

    Devuelve el texto crudo de la respuesta o None. Sin llave no hay
    llamada de red. Primero se intenta el modelo dado (2 intentos);
    si no responde por transporte, se intenta una vez con Groq
    (respaldo, solo si hay llave GROQ_API_KEY); sin llave Groq el
    respaldo se omite y se devuelve None. Por intento, el tiempo
    límite es 20 s. La llave viaja como parámetro ?key= en la URL
    (el patrón REST documentado de Google; las llaves nuevas con
    prefijo "AQ." dan 404 si van en el header x-goog-api-key) y
    nunca se registra en el log: las excepciones que traen
    la URL se redactan antes de registrarse.
    """
    try:
        llave = (api_key or "").strip()
        if not llave:
            return None
        texto = _llamar_modelo(prompt, llave, modelo, etiqueta, 2)
        if texto:
            return texto
        llave_groq = (groq_api_key or "").strip()
        if not llave_groq:
            logger.info(f"🤖 {etiqueta}: Gemini sin respuesta y sin "
                        "respaldo Groq en esta llamada")
            return None
        texto = llamar_groq(prompt, llave_groq, etiqueta=etiqueta)
        if texto:
            logger.info(f"🤖 {etiqueta}: respondió Groq (respaldo)")
            return texto
        return None
    except Exception as e:
        logger.warning(f"🤖 {etiqueta}: error inesperado ({redactar_secretos(e)})")
        return None


def _llamar_modelo(prompt, llave, modelo, etiqueta, intentos):
    """
    Intenta una llamada a un modelo concreto (best-effort).

    Reintenta el timeout, el error de red y los errores HTTP
    transitorios (429 y 5xx, con 10 s de espera, porque Google mismo
    pide reintentarlos); los demás errores HTTP (400/401/403/404) son
    terminales. Devuelve el texto o None. Nunca registra la llave.
    """
    url = URL_GEMINI.format(modelo=modelo) + "?key=" + llave
    headers = {"Content-Type": "application/json"}
    cuerpo = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3,
                             "maxOutputTokens": 300},
    }
    for intento in range(1, intentos + 1):
        try:
            logger.info(f"🤖 {etiqueta}: pidiendo a Gemini "
                        f"({modelo}, intento {intento}/{intentos})...")
            respuesta = requests.post(url, headers=headers, json=cuerpo,
                                      timeout=20)
            respuesta.raise_for_status()
            texto = _extraer_texto_gemini(respuesta.json())
            if not texto:
                logger.warning(f"🤖 {etiqueta}: Gemini respondió "
                               "sin texto")
                return None
            return texto.strip()
        except requests.Timeout:
            logger.warning(f"🤖 {etiqueta}: timeout en intento "
                           f"{intento}/{intentos} ({modelo})")
        except requests.HTTPError as e:
            codigo = (e.response.status_code
                      if e.response is not None else "?")
            # El cuerpo del error dice el porqué (p. ej. el modelo
            # no existe para esta llave); se registra recortado
            # para que el próximo fallo se diagnostique solo.
            # El cuerpo nunca contiene la llave.
            mensaje = ""
            try:
                mensaje = (e.response.json()
                           .get("error", {}).get("message", ""))
            except Exception:
                mensaje = ""
            mensaje = redactar_secretos(mensaje, llave)
            # 429 y 5xx son transitorios (Google mismo pide
            # reintentarlos): se reintenta una vez tras 10 s.
            # 400/401/403/404 son de configuración: no se reintenta.
            if codigo in (429, 500, 502, 503, 504) and intento < intentos:
                logger.warning(f"🤖 {etiqueta}: error HTTP "
                               f"{codigo} ({mensaje[:200]}), "
                               f"reintentando...")
                time.sleep(10)
                continue
            logger.warning(f"🤖 {etiqueta}: error HTTP "
                           f"{codigo} ({mensaje[:200]}), se omite")
            return None
        except requests.RequestException as e:
            # La excepción trae la URL con ?key=: nunca al log cruda.
            logger.warning(f"🤖 {etiqueta}: error de red "
                           f"({redactar_secretos(e, llave)})")
        except Exception as e:
            logger.warning(f"🤖 {etiqueta}: error inesperado "
                           f"({redactar_secretos(e, llave)})")
            return None
        if intento < intentos:
            time.sleep(2)
    logger.warning(f"🤖 {etiqueta}: sin respuesta tras {intentos} "
                   f"intentos ({modelo})")
    return None



class _CompuertaFallo(Exception):
    """La verificación interna falló: descartar IA, no tumbar."""


def _generar_con_compuerta_impl(prompt, llave, llave_groq, etiqueta,
                           verificar, modelo=MODELO_GEMINI):
    """
    Genera texto IA con compuerta de verificación y autocorrección.

    Ningún texto se publica sin comprobar lo que dice: Gemini ->
    si no pasa, se le devuelve el motivo concreto y reintenta una
    vez -> Groq con el motivo -> Groq reintenta una vez. Devuelve
    el texto que pasó o None (el llamador pone fallback/sin texto).
    """
    motivos = []
    texto_rechazado = None

    def _intentar(llamar, prompt_actual, nombre):
        nonlocal motivos, texto_rechazado
        try:
            texto = llamar(prompt_actual)
        except Exception as e:
            logger.warning(f"🤖 {etiqueta}: {nombre} falló ({redactar_secretos(e)})")
            return None
        if not texto:
            return None
        try:
            motivos = verificar(texto) or []
        except Exception as e:
            # La compuerta falló por dentro: no se publica sin
            # comprobar, pero tampoco tumba el aviso/reporte; el
            # llamador pone fallback determinista (28 dic 2026).
            logger.warning(f"🤖 {etiqueta}: la comprobación falló "
                           f"({e}); texto IA descartado")
            raise _CompuertaFallo from e
        if not motivos:
            logger.info(f"✅ {etiqueta}: texto verificado contra "
                        f"datos y SMN ({nombre})")
            return texto.strip()
        texto_rechazado = texto
        logger.warning(
            f"🤖 {etiqueta}: {nombre} no pasó la comprobación, "
            "no se publica. Motivos: " + "; ".join(motivos))
        return None

    def _prompt_correccion():
        return prompt_correccion(prompt, texto_rechazado, motivos)

    if llave:
        texto = _intentar(
            lambda pr: llamar_gemini(pr, llave, modelo,
                                     etiqueta=etiqueta,
                                     groq_api_key=""),
            prompt, "Gemini")
        if texto:
            return texto
        if texto_rechazado:
            texto = _intentar(
                lambda pr: llamar_gemini(pr, llave, modelo,
                                         etiqueta=etiqueta,
                                         groq_api_key=""),
                _prompt_correccion(), "Gemini (autocorrección)")
            if texto:
                return texto
    if llave_groq:
        prompt_groq = (_prompt_correccion() if texto_rechazado
                       else prompt)
        texto = _intentar(
            lambda pr: llamar_groq(pr, llave_groq, etiqueta=etiqueta),
            prompt_groq, "Groq")
        if texto:
            return texto
        if texto_rechazado:
            texto = _intentar(
                lambda pr: llamar_groq(pr, llave_groq,
                                       etiqueta=etiqueta),
                _prompt_correccion(), "Groq (autocorrección)")
            if texto:
                return texto
    return None


def _generar_con_compuerta(prompt, llave, llave_groq, etiqueta,
                           verificar, modelo=MODELO_GEMINI):
    """Compuerta best-effort total: una excepción interna de la
    verificación descarta el texto IA (None) y nunca tumba el
    reporte ni el aviso determinista (auditoría 28 dic 2026)."""
    try:
        return _generar_con_compuerta_impl(
            prompt, llave, llave_groq, etiqueta, verificar,
            modelo=modelo)
    except _CompuertaFallo:
        return None


def obtener_narrativa_semanal(daily, ensemble=None, api_key=None,
                              modelo=MODELO_GEMINI, groq_api_key=None,
                              corroboracion=None):
    """
    Narrativa semanal con compuerta: el texto se comprueba contra
    los 7 días de datos y la corroboración SMN/CONAGUA antes de
    publicarse; si afirma algo falso, la IA reescribe con el
    motivo (Gemini, luego Groq). Sin texto verificado, None.
    """
    try:
        llave = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        llave_groq = (groq_api_key
                      or os.environ.get("GROQ_API_KEY") or "").strip()
        if not llave and not llave_groq:
            logger.info("🤖 Narrador: sin llave GEMINI_API_KEY, "
                        "se omite la sección semanal")
            return None
        if not (daily or {}).get('time'):
            logger.warning("🤖 Narrador: sin datos diarios, se omite")
            return None
        if not corroboracion:
            logger.warning("🤖 Narrador semanal: sin corroboración "
                           "SMN/CONAGUA; el texto no podrá citar "
                           "número de frente")
        ensemble_resumen = None
        if ensemble is not None:
            try:
                ensemble_resumen = _resumen_ensemble_crudo(daily, ensemble)
            except Exception as e:
                logger.warning("🤖 Narrador: sin resumen de ensemble "
                               f"({e})")
        prompt = construir_prompt(daily, ensemble_resumen,
                                  corroboracion=corroboracion)
        ctx = contexto_desde_datos(
            daily=daily, corroboracion=corroboracion,
            fase_info=determinar_fase_frente({'daily': daily},
                                         corroboracion),
            fechas_permitidas=(daily.get('time') or [])[:7],
            rels_default=list(range(min(7, len(daily.get('time') or [])))))
        return _generar_con_compuerta(
            prompt, llave, llave_groq, "Narrador semanal",
            lambda texto: verificar_texto(texto, ctx), modelo=modelo)
    except Exception as e:
        logger.warning(f"🤖 Narrador: error inesperado ({redactar_secretos(e)})")
        return None

# ---------------------------------------------------------------------------
# Narrativa del día: la "actualización" del reporte
# ---------------------------------------------------------------------------

def _fecha_larga(fecha_iso):
    """'viernes 27 de noviembre' a partir de 'YYYY-MM-DD' (sin año)."""
    try:
        dt = datetime.strptime(fecha_iso, "%Y-%m-%d")
        meses = ("", "enero", "febrero", "marzo", "abril", "mayo", "junio",
                 "julio", "agosto", "septiembre", "octubre", "noviembre",
                 "diciembre")
        return (f"{DIAS_ESP.get(dt.strftime('%A'), 'Día').lower()} "
                f"{dt.day} de {meses[dt.month]}")
    except (ValueError, TypeError):
        return str(fecha_iso)


def _hora_corta(valor_iso):
    """'06:52' a partir de 'YYYY-MM-DDTHH:MM' (o '' si no se puede)."""
    try:
        return datetime.fromisoformat(valor_iso).strftime("%H:%M")
    except (ValueError, TypeError):
        return ""


def _viento_dominante_dia(bloques):
    """
    Dirección de viento dominante del día a partir de los bloques.

    La más frecuente entre los 3 bloques; si no hay mayoría (cada
    bloque sopla de un lado distinto) devuelve "variable". Pura.
    """
    dirs = [b.get('viento_dir') for b in (bloques or [])
            if b.get('viento_dir')]
    if not dirs:
        return None
    conteo = {}
    for d in dirs:
        conteo[d] = conteo.get(d, 0) + 1
    mas_frecuente = max(conteo.values())
    ganadoras = [d for d, c in conteo.items() if c == mas_frecuente]
    if len(ganadoras) == 1:
        return ganadoras[0]
    return "variable"


def _es_norte_dir(grados):
    try:
        g = float(grados)
    except (TypeError, ValueError):
        return False
    return g >= 315 or g <= 45


def _valor_dia(daily, clave, indice):
    arr = (daily or {}).get(clave) or []
    if indice < len(arr) and arr[indice] is not None:
        return _num(arr[indice], None)
    return None


def _etiqueta_dia_relativo(daily, indice):
    """'mañana miércoles' / 'pasado mañana jueves' / 'hoy martes'."""
    tiempos = (daily or {}).get('time') or []
    nombre = ""
    if indice < len(tiempos):
        try:
            dt = datetime.strptime(tiempos[indice], "%Y-%m-%d")
            nombre = DIAS_ESP.get(dt.strftime("%A"), "").lower()
        except (ValueError, TypeError):
            nombre = ""
    base = {-2: "antier", -1: "ayer", 0: "hoy", 1: "mañana",
            2: "pasado mañana"}.get(indice, f"en {indice} días")
    return f"{base} {nombre}".strip()


def _serie_frente(datos):
    """
    Serie diaria relativa a hoy: dict {-2: fila, -1: fila, 0..2: fila}.

    Acepta tres formas sin romper índices del resto del sistema:
    - datos['daily'] desde hoy (daily[0]=hoy) + datos['daily_previos']
      con antier y ayer (lo que separa clima/vigilancia al pedir
      past_days=2, para que daily[0] siga siendo hoy en todo).
    - datos['daily'] incluyendo pasado, si datos['fecha_hoy'] o
      datos['current']['time'] dice qué fecha es hoy: se busca por
      fecha, nunca por índice fijo.
    - daily pelón desde hoy, sin previos (compatibilidad).
    """
    datos = datos or {}
    daily = datos.get('daily') or datos
    tiempos = list(daily.get('time') or [])
    hoy = datos.get('fecha_hoy') or (
        (datos.get('current') or {}).get('time') or '')[:10]
    idx_hoy = tiempos.index(hoy) if hoy and hoy in tiempos else 0
    serie = {}
    for rel in range(-2, 3):
        i = idx_hoy + rel
        if 0 <= i < len(tiempos):
            serie[rel] = (daily, i)
    previos = datos.get('daily_previos') or datos.get('previos') or {}
    if isinstance(previos, list):
        previos = {k: [f.get(k) for f in previos]
                   for k in ('time', 'temperature_2m_max',
                             'temperature_2m_min',
                             'precipitation_probability_max',
                             'precipitation_sum',
                             'wind_gusts_10m_max',
                             'wind_direction_10m_dominant')}
    tiempos_prev = list(previos.get('time') or [])
    fecha_hoy = tiempos[idx_hoy] if idx_hoy < len(tiempos) else hoy
    for i, fecha in enumerate(tiempos_prev):
        rel = None
        try:
            rel = (datetime.strptime(fecha, "%Y-%m-%d")
                   - datetime.strptime(fecha_hoy, "%Y-%m-%d")).days
        except (ValueError, TypeError):
            rel = i - len(tiempos_prev)
        if rel in (-2, -1):
            serie[rel] = (previos, i)
    return serie, daily, idx_hoy


def determinar_fase_frente(datos, corroboracion=None):
    """
    Fase local de un frente frío corroborado, por datos de Tempoal.

    El SMN confirma que el frente existe en el país, pero NO dice si
    ya pasó por Tempoal: eso se decide con la serie local de antier,
    ayer, hoy, mañana y pasado mañana (caída de máxima, norte,
    lluvia). Sin ayer/antier un día frío tranquilo post-frente
    quedaba sin evidencia y un residual podía confundirse.

    - "futura": hoy tranquilo/cálido y mañana o pasado hay caída
      fuerte con norte o lluvia de frente (caso 22 dic 2026).
      Si además un frente entró ayer/antier, residual_previo=True:
      se avisa el que viene sin negar el aire residual de hoy.
    - "en_curso": hoy ya hay norte/lluvia de frente y el cambio
      fuerte sigue mañana, o hoy entra sin ser aún día frío.
      También si el SMN confirma hoy el frente en la región
      (Veracruz/Tamaulipas, evento de norte) y en Tempoal ya hay
      viento fuerte hoy, aunque la caída fuerte de máxima sea
      mañana (web 23 dic 2026: decía «viene en camino… desde
      mañana» con el frente 14 entrando hoy; la señal local sola
      no lo vio porque el viento era del noreste y la lluvia era
      solo llovizna).
    - "pasada": entrada con caída/norte/lluvia ayer o antier y hoy
      residual, u hoy fresco/frío sin cambio futuro.
    - "sin_evidencia": sin entrada previa, hoy cálido y tranquilo
      y sin cambio en 2 días; no se afirma que pasó ni que viene.

    Devuelve dict con fase, residual_previo, etiqueta de la entrada
    previa, índice/fecha/etiqueta del cambio y del inicio, y
    máximas de antier/ayer/hoy/cambio. Pura, nunca lanza.
    """
    vacio = {"fase": "sin_evidencia", "indice_cambio": None,
             "indice_inicio": None, "fecha_cambio": None,
             "etiqueta_inicio": None, "etiqueta_cambio": None,
             "tmax_hoy": None, "tmax_cambio": None,
             "tmin_cambio": None, "residual_previo": False,
             "etiqueta_entrada_previa": None,
             "tmax_ayer": None, "tmax_antier": None,
             "viento_fuerte_hoy": False,
             "smn_region_hoy": False, "rafaga_hoy": None,
             "smn_desde": None}
    try:
        datos = datos or {}
        serie, daily, idx_hoy = _serie_frente(datos)
        hourly = datos.get('hourly') or {}

        def valor(rel, clave):
            if rel not in serie:
                return None
            d, i = serie[rel]
            return _valor_dia(d, clave, i)

        tmax = {rel: valor(rel, 'temperature_2m_max')
                for rel in range(-2, 3)}
        tmin = {rel: valor(rel, 'temperature_2m_min')
                for rel in range(-2, 3)}

        def senal(rel):
            rafaga = valor(rel, 'wind_gusts_10m_max') or 0
            direccion = valor(rel, 'wind_direction_10m_dominant')
            prob = valor(rel, 'precipitation_probability_max') or 0
            lluvia = valor(rel, 'precipitation_sum') or 0
            norte = _es_norte_dir(direccion) and rafaga >= 35
            # En días pasados la lluvia ya cayó: el acumulado manda,
            # la probabilidad de ese día ya no dice nada.
            lluvia_frente = lluvia >= 2 and (prob >= 50 or rel < 0)
            return norte or lluvia_frente

        # Hourly de hoy: solo si hourly empieza hoy (si trae pasado,
        # se busca el tramo de la fecha de hoy por su time).
        horas = list(hourly.get('time') or [])
        fecha_hoy = (daily.get('time') or [None])[idx_hoy] \
            if idx_hoy < len(daily.get('time') or []) else None
        idx_h = [i for i, t in enumerate(horas)
                 if fecha_hoy and str(t)[:10] == fecha_hoy] or \
            list(range(min(24, len(horas))))
        rafagas_hoy = [(hourly.get('wind_gusts_10m') or [None] * 999)[i]
                       if i < len(hourly.get('wind_gusts_10m') or [])
                       else None for i in idx_h]
        dirs_hoy = [(hourly.get('wind_direction_10m') or [None] * 999)[i]
                    if i < len(hourly.get('wind_direction_10m') or [])
                    else None for i in idx_h]
        probs_hoy = [p for p in
                     [(hourly.get('precipitation_probability')
                       or [None] * 999)[i]
                      if i < len(hourly.get('precipitation_probability')
                                 or []) else None for i in idx_h]
                     if p is not None]
        norte_hoy_horario = any(
            _es_norte_dir(dirs_hoy[i]) and (rafagas_hoy[i] or 0) >= 40
            for i in range(min(len(dirs_hoy), len(rafagas_hoy))))
        # Viento fuerte HOY en Tempoal, venga del norte o del
        # noreste (el frente entrando por el golfo sopla NE antes
        # de girar a norte): ráfaga fuerte a secas, o ráfaga media
        # del cuadrante norte-noreste.
        def _cuadrante_norte(direccion):
            return direccion is not None and (
                direccion >= 315 or direccion <= 90)
        rafaga_hoy = max(
            [r for r in rafagas_hoy if r is not None]
            + [valor(0, 'wind_gusts_10m_max') or 0])
        viento_fuerte_hoy = bool(
            rafaga_hoy >= 45
            or (_cuadrante_norte(
                    valor(0, 'wind_direction_10m_dominant'))
                and rafaga_hoy >= 35)
            or any(_cuadrante_norte(dirs_hoy[i])
                   and (rafagas_hoy[i] or 0) >= 40
                   for i in range(min(len(dirs_hoy),
                                      len(rafagas_hoy)))))
        # SMN hoy en la región: frente numerado + Veracruz/
        # Tamaulipas + fenómeno de norte en el aviso vigente.
        corr = corroboracion or {}
        fenomenos = corr.get('fenomenos') or {}
        # El aviso puede ser de ayer y decir «a partir de mañana»:
        # frente_region_desde es la fecha real de entrada a la
        # región. Sin esa fecha (corroboraciones viejas/simuladas)
        # se asume hoy, como antes.
        smn_desde = corr.get('frente_region_desde')
        smn_ya_en_region = bool(
            not smn_desde or not fecha_hoy or smn_desde <= fecha_hoy)
        smn_region_hoy = bool(
            aviso_smn_leido(corr)
            and corr.get('frente_numero')
            and (corr.get('menciona_veracruz')
                 or corr.get('menciona_tamaulipas')
                 or corr.get('menciona_region'))
            and (fenomenos.get('norte') or corr.get('norte_rachas'))
            and smn_ya_en_region)
        hoy_senal = bool(senal(0) or norte_hoy_horario
                         or (probs_hoy and max(probs_hoy) >= 60
                             and (valor(0, 'precipitation_sum')
                                  or 0) >= 2))

        cambio = None
        for i in (1, 2):
            if tmax[0] is None or tmax[i] is None:
                continue
            caida_dia = ((tmax[i - 1] - tmax[i])
                         if tmax[i - 1] is not None else 0)
            caida_acum = tmax[0] - tmax[i]
            if ((caida_dia >= 5 and (senal(i) or caida_dia >= 8))
                    or (caida_acum >= 8 and senal(i))):
                cambio = i
                break

        hoy_fresco = bool(
            (tmax[0] is not None and tmax[0] <= 24)
            or (tmin[0] is not None and tmin[0] <= 15
                and (tmax[0] is None or tmax[0] <= 26)))

        # Entrada ayer/antier: caída contra el día anterior con
        # norte o lluvia ese día (o caída seca muy fuerte), y hoy
        # sin rebote cálido completo. Antier no tiene día previo en
        # la serie: basta día frío con señal y ayer/hoy frescos.
        entrada_previa = None
        for rel in (-1, -2):
            if tmax[rel] is None:
                continue
            caida = (tmax[rel - 1] - tmax[rel]
                     if rel - 1 in tmax and tmax[rel - 1] is not None
                     else None)
            rebote = (tmax[0] is not None
                      and tmax[0] >= tmax[rel] + 6
                      and not hoy_fresco)
            if rebote:
                continue
            if caida is not None:
                if (caida >= 4 and senal(rel)) or caida >= 7:
                    entrada_previa = rel
                    break
            elif senal(rel) and tmax[rel] <= 24 and (
                    hoy_fresco or (tmax[-1] is not None
                                   and tmax[-1] <= 25)):
                entrada_previa = rel
                break

        caida_manana = (
            tmax[0] - tmax[1]
            if tmax[0] is not None and tmax[1] is not None else 0)
        if cambio is not None and (
                hoy_senal
                or (smn_region_hoy and viento_fuerte_hoy)
                # SMN pone el frente/norte hoy sobre la región y
                # la caída fuerte es mañana: está entrando hoy
                # aunque a la hora de generar el viento local aún
                # no apriete. Decir «viene en camino, empieza
                # mañana» contradice al aviso/tarjeta de hoy.
                or (smn_region_hoy and cambio == 1
                    and caida_manana >= 5)):
            fase = "en_curso"
        elif cambio is not None:
            fase = "futura"
        elif smn_region_hoy and viento_fuerte_hoy \
                and caida_manana >= 3 and not hoy_fresco:
            # Sin caída «de frente» mañana según el umbral, pero el
            # SMN pone el frente en la región hoy, ya sopla fuerte
            # en Tempoal y mañana baja: está entrando hoy.
            fase = "en_curso"
            cambio = 1
        elif hoy_senal and not hoy_fresco:
            fase = "en_curso"
        elif entrada_previa is not None:
            fase = "pasada"
        elif hoy_fresco:
            fase = "pasada"
        else:
            fase = "sin_evidencia"

        inicio = cambio
        if cambio == 2 and (senal(1) or (
                tmax[0] is not None and tmax[1] is not None
                and tmax[0] - tmax[1] >= 2)):
            inicio = 1
        tiempos = daily.get('time') or []

        def etiqueta(rel):
            if rel is None or rel not in serie:
                return None
            d, i = serie[rel]
            base = {-2: "antier", -1: "ayer", 0: "hoy",
                    1: "mañana", 2: "pasado mañana"}.get(rel, "")
            nombre = ""
            t = (d.get('time') or [])
            if i < len(t):
                try:
                    dt = datetime.strptime(t[i], "%Y-%m-%d")
                    nombre = DIAS_ESP.get(
                        dt.strftime("%A"), "").lower()
                except (ValueError, TypeError):
                    nombre = ""
            return f"{base} {nombre}".strip()

        return {
            "fase": fase,
            "indice_cambio": cambio,
            "indice_inicio": inicio,
            "fecha_cambio": (tiempos[idx_hoy + cambio]
                             if cambio is not None
                             and idx_hoy + cambio < len(tiempos)
                             else None),
            "etiqueta_inicio": etiqueta(inicio),
            "etiqueta_cambio": etiqueta(cambio),
            "tmax_hoy": tmax[0],
            "tmax_cambio": tmax[cambio] if cambio is not None else None,
            "tmin_cambio": tmin[cambio] if cambio is not None else None,
            "residual_previo": entrada_previa is not None,
            "etiqueta_entrada_previa": etiqueta(entrada_previa),
            "tmax_ayer": tmax[-1],
            "tmax_antier": tmax[-2],
            "viento_fuerte_hoy": viento_fuerte_hoy,
            "smn_region_hoy": smn_region_hoy,
            "rafaga_hoy": rafaga_hoy,
            "smn_desde": smn_desde,
        }
    except Exception:
        return vacio


def texto_respaldo_frente(datos, corroboracion, fase_info=None):
    """
    Fallback simple y correcto por fase si Gemini y Groq fallan o
    contradicen la fase. Sin tecnicismos; None si no hay frente
    corroborado o no hay evidencia local de fase.
    """
    if not corroboracion or not corroboracion.get('frente_numero'):
        return None
    info = fase_info or determinar_fase_frente(datos, corroboracion)
    fase = info.get("fase")
    numero = corroboracion['frente_numero']
    tmax_cambio = info.get("tmax_cambio")
    frio = (f", con máxima de solo {round(tmax_cambio)}°"
            if tmax_cambio is not None else "")
    if fase == "futura":
        inicio = info.get("etiqueta_inicio") or "mañana"
        cambio = info.get("etiqueta_cambio") or inicio
        cuando = (f"desde {inicio} empieza el cambio"
                  if inicio != cambio else
                  f"{inicio} empieza el cambio")
        previo = ("Hoy sigue el aire frío que dejó el frente "
                  "anterior. " if info.get("residual_previo") else "")
        return (
            previo +
            f"Ojo: viene en camino otro frente frío, el número "
            f"{numero}, y {cuando}, con viento fuerte del norte y "
            f"descenso de temperatura hacia {cambio}{frio}. "
            "Aseguren cosas sueltas y tengan chamarra buena a la "
            "mano."
            if info.get("residual_previo") else
            f"Ojo: viene en camino el frente frío número {numero} y "
            f"{cuando}, con viento fuerte del norte y descenso de "
            f"temperatura hacia {cambio}{frio}. Aseguren cosas "
            "sueltas y tengan chamarra buena a la mano.")
    if fase == "en_curso":
        return (
            f"Hoy entra el frente frío número {numero} en Tempoal, "
            "con viento fuerte del norte y descenso de temperatura"
            f"{frio}. Aseguren cosas sueltas y salgan con chamarra "
            "buena.")
    if fase == "pasada":
        entrada = info.get("etiqueta_entrada_previa")
        cuando = f" Entró {entrada}." if entrada else ""
        return (
            "Hoy se siente el aire frío que dejó el frente frío "
            f"número {numero}: ambiente fresco, ideal chamarra "
            f"temprano y en la noche.{cuando}")
    return None



def construir_prompt_dia(datos, ensemble=None, corroboracion=None):
    """
    Arma el prompt de la narrativa del día (pura): condiciones
    actuales, los 3 bloques con su probabilidad real de lluvia,
    resumen de las 24 horas, tendencia de presión y sol.

    `datos` es el dict completo de Open-Meteo (current + hourly +
    daily). Con `ensemble`, las probabilidades de lluvia de los
    bloques son las reales del ensemble ECMWF.
    """
    from .formato import nivel_confianza, obtener_bloques_diarios
    from .interpretador import frase_lluvia

    datos = datos or {}
    daily = datos.get('daily') or {}
    hourly = datos.get('hourly') or {}
    current = datos.get('current') or {}
    hoy = (daily.get('time') or [None])[0]

    lineas = [f"Datos de HOY, {_fecha_larga(hoy)}, en Tempoal, "
              "Veracruz (Open-Meteo, modelos GFS/ECMWF):"]

    temp_ahora = _num(current.get('temperature_2m'), None)
    sens_ahora = _num(current.get('apparent_temperature'), None)
    humedad = current.get('relative_humidity_2m')
    viento_ahora = current.get('wind_speed_10m')
    codigo_ahora = _etiqueta_codigo(current.get('weather_code'))
    partes_ahora = []
    if temp_ahora is not None:
        partes_ahora.append(f"{round(temp_ahora, 1)} °C")
    if sens_ahora is not None:
        partes_ahora.append(f"sensación {round(sens_ahora, 1)} °C")
    if humedad is not None:
        partes_ahora.append(f"humedad {round(_num(humedad))}%")
    if viento_ahora is not None:
        partes_ahora.append(f"viento {round(_num(viento_ahora), 1)} km/h")
    partes_ahora.append(codigo_ahora)
    lineas.append("- Ahora: " + ", ".join(partes_ahora) + ".")

    try:
        bloques = obtener_bloques_diarios(datos, ensemble=ensemble)
    except Exception:
        bloques = []
    for bloque in bloques:
        nombre = (bloque.get('nombre') or '').upper()
        prob = bloque.get('prob_max')
        temp_media = bloque.get('temp_media')
        sens_media = bloque.get('sensacion_media')
        viento_dir = bloque.get('viento_dir') or "variable"
        v_min = bloque.get('viento_min')
        v_max = bloque.get('viento_max')
        presion = bloque.get('presion_media')
        etiqueta = _etiqueta_codigo(bloque.get('codigo'))
        partes = []
        if prob is not None:
            partes.append(
                f"lluvia {round(_num(prob))}%"
                + (" (ensemble ECMWF)" if ensemble is not None else ""))
        if temp_media is not None:
            partes.append(
                f"{round(_num(temp_media), 1)} °C de media "
                f"(grado que muestra la tarjeta/web en este bloque: "
                f"{round(_num(temp_media))}°)")
        if (sens_media is not None and temp_media is not None
                and abs(_num(sens_media) - _num(temp_media)) >= 3):
            partes.append(f"se sentirá de {round(_num(sens_media), 1)} °C")
        if v_min is not None and v_max is not None:
            partes.append(
                f"viento {viento_dir.lower()} "
                f"{round(_num(v_min))}–{round(_num(v_max))} km/h")
        if presion is not None:
            partes.append(f"presión {round(_num(presion))} hPa")
        partes.append(etiqueta)
        # La intensidad de lluvia es la misma que dice la tarjeta:
        # frase_lluvia usa la probabilidad de lluvia FUERTE del
        # ensemble, que el prompt no incluía y por eso la narrativa
        # decía "lluvia ligera" donde la tarjeta decía "chubascos
        # fuertes". Al darle la frase exacta, ambas dicen lo mismo.
        try:
            frase_tarjeta = frase_lluvia(bloque)
        except Exception:
            frase_tarjeta = None
        if frase_tarjeta:
            partes.append(f"la tarjeta dice: «{frase_tarjeta}»")
        lineas.append(f"- {nombre} ({bloque.get('horas', '')}): "
                      + ", ".join(partes) + ".")

    temps_24 = [t for t in (hourly.get('temperature_2m') or [])[:24]
                if t is not None]
    probs_24 = [p for p in
                (hourly.get('precipitation_probability') or [])[:24]
                if p is not None]
    rafagas_24 = [r for r in (hourly.get('wind_gusts_10m') or [])[:24]
                  if r is not None]
    presiones_24 = [p for p in (hourly.get('surface_pressure') or [])[:24]
                    if p is not None]
    resumen_24 = []
    if temps_24:
        resumen_24.append(
            f"mínima {round(min(temps_24), 1)} °C, "
            f"máxima {round(max(temps_24), 1)} °C")
    if probs_24:
        resumen_24.append(
            f"prob. máxima de lluvia {round(max(probs_24))}%")
    if rafagas_24:
        resumen_24.append(f"ráfaga máxima {round(max(rafagas_24))} km/h")
    if resumen_24:
        lineas.append("- En 24 h: " + ", ".join(resumen_24) + ".")
    # Viento del día en una sola dirección: la dominante entre los
    # bloques, o "variable" si cada bloque sopla de un lado. Así la
    # narrativa no junta dos direcciones opuestas en una frase ni
    # mezcla la velocidad sostenida con las ráfagas en un número.
    viento_dia = _viento_dominante_dia(bloques)
    if viento_dia:
        sostenido = (max((b.get('viento_max') or 0) for b in bloques)
                     if bloques else 0)
        rafaga = round(max(rafagas_24)) if rafagas_24 else None
        linea_viento = f"- Viento del día: {viento_dia.lower()}"
        if sostenido:
            linea_viento += f", sostenido máx. {round(sostenido)} km/h"
        if rafaga is not None:
            linea_viento += f", ráfagas hasta {rafaga} km/h"
        lineas.append(linea_viento + ".")
    if len(presiones_24) >= 2:
        delta = round(presiones_24[-1] - presiones_24[0], 1)
        sentido = ("baja" if delta < 0 else
                   "sube" if delta > 0 else "se mantiene")
        lineas.append(
            f"- Presión: de {round(presiones_24[0])} hPa a "
            f"{round(presiones_24[-1])} hPa ({sentido} "
            f"{abs(delta)} hPa en el día).")

    amanecer = _hora_corta((daily.get('sunrise') or [None])[0])
    atardecer = _hora_corta((daily.get('sunset') or [None])[0])
    if amanecer or atardecer:
        lineas.append(f"- Amanecer {amanecer or 's/d'} | "
                      f"Atardecer {atardecer or 's/d'}.")
    try:
        confianza = nivel_confianza(bloques)[0] if bloques else None
    except Exception:
        confianza = None
    if confianza:
        lineas.append(f"- Confianza del pronóstico: {confianza}.")

    # Ayer y antier: sin esto no se sabe si el frente ya entró y
    # hoy es residual (pedido de Genaro, 22 dic 2026).
    serie_prev, _d, _i = _serie_frente(datos)
    for rel in (-2, -1):
        if rel not in serie_prev:
            continue
        d_prev, i_prev = serie_prev[rel]
        tmax_p = _valor_dia(d_prev, 'temperature_2m_max', i_prev)
        if tmax_p is None:
            continue
        lluvia_p = _valor_dia(d_prev, 'precipitation_sum', i_prev)
        rafaga_p = _valor_dia(d_prev, 'wind_gusts_10m_max', i_prev)
        partes_p = [f"máxima {round(tmax_p)} °C"]
        if lluvia_p:
            partes_p.append(f"lluvia {round(lluvia_p)} mm")
        if rafaga_p is not None:
            partes_p.append(f"ráfagas hasta {round(rafaga_p)} km/h")
        base_p = "Antier" if rel == -2 else "Ayer"
        lineas.append(f"- {base_p}: " + ", ".join(partes_p) + ".")

    # Próximos dos días: sin esto el modelo no puede saber si un
    # frente corroborado viene en camino o ya pasó (error 22 dic).
    for i in (1, 2):
        tmax_i = _valor_dia(daily, 'temperature_2m_max', i)
        if tmax_i is None:
            continue
        tmin_i = _valor_dia(daily, 'temperature_2m_min', i)
        prob_i = _valor_dia(daily, 'precipitation_probability_max', i)
        rafaga_i = _valor_dia(daily, 'wind_gusts_10m_max', i)
        partes_i = [f"máxima {round(tmax_i)} °C"]
        if tmin_i is not None:
            partes_i.append(f"mínima {round(tmin_i)} °C")
        if prob_i is not None:
            partes_i.append(f"prob. lluvia {round(prob_i)}%")
        if rafaga_i is not None:
            partes_i.append(f"ráfagas hasta {round(rafaga_i)} km/h")
        lineas.append(
            f"- {_etiqueta_dia_relativo(daily, i).capitalize()}: "
            + ", ".join(partes_i) + ".")

    if corroboracion and corroboracion.get('frente_numero'):
        numero = corroboracion['frente_numero']
        info = determinar_fase_frente(datos, corroboracion)
        fase = info["fase"]
        if fase == "futura":
            inicio = info.get("etiqueta_inicio") or "mañana"
            cambio = info.get("etiqueta_cambio") or inicio
            residual = ""
            if info.get("residual_previo"):
                entrada = info.get("etiqueta_entrada_previa") or "ayer"
                residual = (
                    f" Ojo: un frente anterior entró {entrada} y hoy "
                    "se siente su aire frío residual; puedes decir "
                    "eso, pero el frente número "
                    f"{numero} es OTRO que viene en camino: nunca "
                    "digas que este ya pasó o ya dejó aire.")
            lineas.append(
                "- Fuente oficial SMN (CONAGUA): el frente frío número "
                f"{numero} viene en camino hacia Tempoal; todavía NO "
                f"ha pasado. El cambio empieza {inicio} y la caída "
                f"fuerte se siente {cambio}. AVISA desde hoy: dilo "
                "así, por ejemplo 'viene en camino el frente frío "
                f"número {numero}', di cuándo empieza el cambio, "
                "viento fuerte del norte en palabras, asegurar cosas "
                "sueltas y chamarra buena. PROHIBIDO decir que ya "
                "pasó o que dejó aire frío/fresco." + residual)
        elif fase == "en_curso":
            lineas.append(
                "- Fuente oficial SMN (CONAGUA): el frente frío número "
                f"{numero} está entrando HOY en Tempoal. Dilo así, "
                "con viento fuerte del norte en palabras, asegurar "
                "cosas sueltas y chamarra. PROHIBIDO decir que ya "
                "pasó, que dejó aire frío o que apenas viene en "
                "camino. El viento que describas es SOLO el de "
                "Tempoal según los datos de arriba.")
        elif fase == "pasada":
            entrada = info.get("etiqueta_entrada_previa")
            cuando = f" Entró {entrada}." if entrada else ""
            lineas.append(
                "- Fuente oficial SMN (CONAGUA): el frente frío número "
                f"{numero} YA PASÓ por Tempoal.{cuando} Lo de hoy es "
                "el aire frío que dejó, NO el frente entrando: dilo "
                "así, por ejemplo 'el aire frío que dejó el frente "
                f"frío número {numero}'. Nunca digas que viene en "
                "camino o que va a traer viento nuevo.")
        else:
            lineas.append(
                "- Fuente oficial SMN (CONAGUA): hay un frente frío "
                f"número {numero} en el país, pero en Tempoal hoy no "
                "hay señal local de entrada ni de aire residual ni "
                "cambio en dos días. NO digas que ya pasó, que dejó "
                "aire frío ni que viene en camino; describe solo el "
                "clima de hoy en Tempoal.")
    municipal = (corroboracion or {}).get('municipal') or {}
    for fecha in sorted(municipal)[:3]:
        m = municipal[fecha]
        lineas.append(
            f"- Pronóstico oficial SMN para Tempoal {fecha}: "
            f"máxima {m.get('tmax')}°, mínima {m.get('tmin')}°, "
            f"lluvia {m.get('prec')} mm (prob. "
            f"{m.get('probprec')}%), ráfagas {m.get('rafagas')} "
            f"km/h, {m.get('desciel')}.")
    if corroboracion and not aviso_smn_leido(corroboracion):
        lineas.append(
            "- No se pudo leer el aviso del SMN/CONAGUA en esta "
            "corrida (solo hay pronóstico municipal): no pongas "
            "número de frente, no cites el aviso ni digas que no "
            "confirma frente; descríbelo en palabras.")
    elif corroboracion and not corroboracion.get('frente_numero'):
        lineas.append(
            "- Fuente oficial SMN (CONAGUA): el aviso vigente no "
            "confirma un frente frío numerado; no llames frente "
            "frío a ningún descenso, descríbelo en palabras.")
    elif not corroboracion:
        lineas.append(
            "- Sin corroboración del SMN/CONAGUA en esta corrida: "
            "no pongas número de frente ni cites al SMN.")
    lineas.append("")
    lineas.append(
        "Eres el meteorólogo de Protección Civil de Tempoal. Escribe "
        "UN párrafo corto (3 a 5 líneas, unas 500 caracteres) en "
        "español, AMIGABLE para la gente común de Tempoal, como "
        "MeteoAlert: interpreta los datos, no los listes. Varía la "
        "forma de empezar cada día, nunca uses la misma plantilla. "
        "PROHIBIDO escribir km/h, hPa, mb, mm, presión (ni alta ni baja) "
        "o porcentajes: eso no le dice nada a la gente. El viento "
        "se dice en palabras según su fuerza: si las ráfagas pasan "
        "de 45 km/h di viento muy fuerte y qué asegurar; 30-45 "
        "viento fuerte que se va a sentir; menos de eso, viento "
        "tranquilo o ni lo menciones. La presión nunca se nombra: "
        "solo su efecto (si sube, el tiempo se estabiliza y se "
        "despeja; si baja fuerte, viene cambio o lluvia). La "
        "lluvia se dice en palabras: no llueve, puede llover, "
        "lluvia casi segura, lluvia fuerte. La temperatura se dice "
        "como sensación y qué ponerse (chamarra, paraguas). Si hay "
        "un evento importante (frente frío confirmado, norte, "
        "tormenta, calor o frío extremo) dilo claro al principio, "
        "que nadie se sorprenda. Usa SOLO los datos de arriba: no inventes "
        "fechas, frentes con nombre, ni récords, y no escribas años. "
        "Si un fenómeno no aparece en los datos, no lo menciones. "
        "La intensidad de lluvia de cada bloque es la que dice la "
        "tarjeta en los datos: si dice chubascos fuertes, no digas "
        "lluvia ligera, y al revés. Del viento habla con una sola "
        "dirección (la dominante del día) o di 'variable' si cambia: "
        "no juntes dos direcciones en una frase, y no mezcles la "
        "velocidad sostenida con las ráfagas en un solo número. "
        "Las temperaturas van con número y grado, ejemplo 16°, nunca en letra. "
        "Si citas un grado de un bloque (por la mañana, por la tarde, "
        "por la noche), usa el grado que muestra la tarjeta/web en ese "
        "bloque, no la máxima de las 24 h ni la de otro modelo: si las "
        "fuentes difieren más de 2°, no pongas grado exacto de ese "
        "bloque o pon el del bloque. Revisa tu ortografía y mayúsculas antes de responder. No saludes ni te presentes, solo la actualización.")
    return "\n".join(lineas)


def obtener_narrativa_dia(datos, ensemble=None, api_key=None,
                          modelo=MODELO_GEMINI, groq_api_key=None,
                          permitir_respaldo_groq=True,
                          corroboracion=None):
    """
    Narrativa del día (caption diario y web) con compuerta: antes
    de publicar se comprueba cada afirmación contra antier, ayer,
    hoy, mañana y pasado mañana y contra el SMN/CONAGUA (aviso,
    número de frente, región, fenómeno y pronóstico municipal de
    Tempoal). Si no pasa, la IA reescribe con el motivo concreto
    (Gemini, luego Groq); si ambas fallan, fallback simple por
    fase verificado por construcción, o None.
    """
    fase_info = determinar_fase_frente(datos, corroboracion)
    fase = fase_info["fase"]
    residual = bool(fase_info.get("residual_previo")
                    and fase == "futura")
    daily = (datos or {}).get('daily') or {}
    tiempos = daily.get('time') or []

    def _contexto():
        rels = [0]
        if fase in ("futura", "en_curso"):
            rels += [1, 2]
        if residual or fase == "pasada":
            rels += [-2, -1]
        fechas = []
        serie, _d, idx_hoy = _serie_frente(datos)
        for rel in rels:
            if rel in serie:
                d_rel, i_rel = serie[rel]
                t_rel = d_rel.get('time') or []
                if i_rel < len(t_rel):
                    fechas.append(t_rel[i_rel])
        return contexto_desde_datos(
            datos=datos, corroboracion=corroboracion,
            fase_info=fase_info, fechas_permitidas=fechas,
            rels_default=rels)

    def _fallback():
        texto = texto_respaldo_frente(datos, corroboracion, fase_info)
        if texto:
            motivos = verificar_texto(texto, _contexto())
            if motivos:
                logger.warning("🤖 Narrativa del día: ni el "
                               "fallback pasó la comprobación "
                               f"({'; '.join(motivos)}), se omite")
                return None
            logger.info("🤖 Narrativa del día: fallback simple por "
                        f"fase de frente ({fase}), verificado")
        return texto

    try:
        llave = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        llave_groq = ((groq_api_key
                       or os.environ.get("GROQ_API_KEY") or "").strip()
                      if permitir_respaldo_groq else "")
        if not llave and not llave_groq:
            logger.info("🤖 Narrativa del día: sin llave "
                        "GEMINI_API_KEY, se omite")
            return _fallback()
        if not tiempos:
            logger.warning("🤖 Narrativa del día: sin datos diarios, "
                           "se omite")
            return None
        if not corroboracion:
            logger.warning("🤖 Narrativa del día: SMN/CONAGUA no "
                           "corroboró; texto sin número de frente "
                           "o fallback")
        prompt = construir_prompt_dia(datos, ensemble=ensemble,
                                      corroboracion=corroboracion)
        ctx = _contexto()
        texto = _generar_con_compuerta(
            prompt, llave, llave_groq, "Narrativa del día",
            lambda t: verificar_texto(t, ctx), modelo=modelo)
        return texto if texto else _fallback()
    except Exception as e:
        logger.warning(f"🤖 Narrativa del día: error inesperado ({redactar_secretos(e)})")
        return _fallback()


# ---------------------------------------------------------------------------
# Interpretación de la gráfica de frío de Navidad
# ---------------------------------------------------------------------------

def construir_prompt_navidad(distribucion):
    """
    Arma el prompt para leer la gráfica de Navidad (pura).

    `distribucion` es el dict de distribucion_minima_navidad: la
    distribución de la mínima del 25 de diciembre por rango, el
    rango más probable, P(<12), P(<10) y la probabilidad de lluvia
    esa noche (si hay dato). El prompt lleva la distribución
    completa más los datos clave ya calculados.
    """
    dist = distribucion or {}
    pares = dist.get('distribucion') or []
    if not pares:
        return ""

    lineas = ["Distribución de la mínima para la noche del 24 al 25 "
              "de diciembre en Tempoal, según el ensemble GFS "
              "(31 miembros):"]
    for etiqueta, pct in pares:
        lineas.append(f"- {etiqueta}: {pct}%")
    mas_probable = dist.get('mas_probable')
    if mas_probable:
        etiqueta, pct = mas_probable
        lineas.append(
            f"Lo más probable: {frase_rango_minima(etiqueta)} ({pct}%).")
    if dist.get('prob_frio') is not None:
        lineas.append(
            f"Frío (<12 °C): {dist.get('prob_frio')}%. "
            f"Muy frío (<10 °C): {dist.get('prob_muy_frio', 0)}%.")
    if dist.get('prob_lluvia') is not None:
        lineas.append(
            f"Probabilidad de lluvia esa noche: {dist['prob_lluvia']}%.")
    lineas.append("")
    lineas.append(
        "Eres el meteorólogo de Protección Civil de Tempoal. Escribe "
        "1 o 2 líneas cortas en español, con tono serio y amigable, "
        "leyendo esta distribución: dónde se concentra el frío, cuál "
        "es la mínima más probable, si el 25 de diciembre en sí pinta "
        "frío o no, y si lloverá esa noche. Usa SOLO los números de "
        "arriba: no inventes fechas fuera del 24 al 26 de diciembre, "
        "ni récords, y no escribas años. No saludes ni te presentes, "
        "solo la lectura.")
    return "\n".join(lineas)


def _motivos_navidad(texto, dist, fechas):
    """Compuerta de Navidad: grados y % solo de la distribución."""
    ctx = contexto_desde_alertas([], fechas_permitidas=fechas,
                                 smn_intentado=False)
    motivos = verificar_texto(texto, ctx, publico=False)
    permitidos_grados, permitidos_pct = set(), set()
    for etiqueta, pct in dist.get('distribucion') or []:
        for n in __import__('re').findall(r"\d+", str(etiqueta)):
            permitidos_grados.add(int(n))
        if pct is not None:
            permitidos_pct.add(int(round(float(pct))))
    for clave in ('prob_frio', 'prob_muy_frio', 'prob_lluvia'):
        if dist.get(clave) is not None:
            permitidos_pct.add(int(round(float(dist[clave]))))
    norm = _normalizar_verificacion(texto)
    import re as _re
    for g in _re.findall(r"(-?\d{1,2})\s*(?:°|grados?\b)", norm):
        if permitidos_grados and not any(
                abs(int(g) - x) <= 1 for x in permitidos_grados):
            motivos.append(f"cita {g}° y ese grado no está en la "
                           "distribución de Navidad")
    for pct in _re.findall(r"(\d{1,3})\s*%", norm):
        if permitidos_pct and int(pct) not in permitidos_pct:
            motivos.append(f"cita {pct}% y ese porcentaje no está "
                           "en la distribución de Navidad")
    if "frente" in norm:
        motivos.append("menciona un frente y la distribución no "
                       "confirma ningún frente")
    return motivos


def obtener_interpretacion_navidad(datos_navidad, api_key=None,
                                   modelo=MODELO_GEMINI,
                                   groq_api_key=None):
    """Lectura de Navidad con compuerta y autocorrección."""
    try:
        dist = datos_navidad or {}
        if not dist.get('distribucion'):
            logger.info("🤖 Navidad: sin datos de distribución, se omite")
            return None
        llave = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        llave_groq = (groq_api_key
                      or os.environ.get("GROQ_API_KEY") or "").strip()
        if not llave and not llave_groq:
            logger.info("🤖 Navidad: sin llave GEMINI_API_KEY, se omite")
            return None
        prompt = construir_prompt_navidad(dist)
        fechas = []
        fecha_25 = dist.get('fecha')
        if fecha_25 is not None:
            for delta in (-1, 0, 1):
                try:
                    fechas.append(
                        (fecha_25 + timedelta(days=delta)).isoformat())
                except (AttributeError, TypeError):
                    continue
        return _generar_con_compuerta(
            prompt, llave, llave_groq, "Navidad",
            lambda t: _motivos_navidad(t, dist, fechas),
            modelo=modelo)
    except Exception as e:
        logger.warning(f"🤖 Navidad: error inesperado ({redactar_secretos(e)})")
        return None


# ---------------------------------------------------------------------------
# Interpretación especial: cumpleaños de Ariz (29 de diciembre)
# ---------------------------------------------------------------------------

def construir_prompt_cumple_ariz(resumen):
    """Prompt para una frase amable y simple sobre el cumple de Ariz."""
    resumen = resumen or {}
    bloques = resumen.get('bloques') or {}
    if not bloques:
        return ""
    dias = resumen.get('dias_faltan')
    if dias == 0:
        momento = "El cumpleaños es hoy."
        saludo = "Puedes sonar festivo, pero no saludes."
    elif dias == 1:
        momento = "El cumpleaños es mañana."
        saludo = "No felicites todavía y no saludes."
    else:
        momento = f"Todavía faltan {dias} días para el cumpleaños."
        saludo = "No felicites todavía y no saludes."

    return "\n".join([
        "Datos simples del clima en Tempoal para el cumpleaños de Ariz:",
        f"- Por la mañana: unos {round(bloques['manana']['mediana'])} grados.",
        f"- En la tarde: unos {round(bloques['tarde']['mediana'])} grados.",
        f"- En la noche: unos {round(bloques['noche']['mediana'])} grados.",
        f"- {momento}",
        "",
        "Escribe una sola frase corta, bonita y fácil de entender, "
        "como consejo para disfrutar esa noche. No repitas números ni "
        "porcentajes. No uses palabras técnicas ni símbolos raros. "
        f"{saludo} No inventes lluvia, viento ni ningún fenómeno.",
    ])


def validar_interpretacion_cumple_ariz(texto, resumen):
    """Acepta solo una frase simple, sin tecnicismos ni felicitación temprana."""
    if not texto or not str(texto).strip():
        return False
    texto = " ".join(str(texto).split())
    if len(texto) > 180:
        return False
    if any(caracter.isdigit() for caracter in texto):
        return False
    if any(simbolo in texto for simbolo in ("%", "≤", "≥", "°")):
        return False
    if motivos_basura(texto, exigir_largo=False):
        return False
    normalizado = _sin_acentos(texto.lower())
    palabras_tecnicas = (
        "ensemble", "gfs", "minima", "probabilidad", "incertidumbre",
        "mediana", "percentil", "modelo", "pronostico",
    )
    if any(palabra in normalizado for palabra in palabras_tecnicas):
        return False
    dias = (resumen or {}).get("dias_faltan")
    if dias is None or dias > 0:
        if "felicidades" in normalizado or "feliz cumple" in normalizado:
            return False
    return True


def obtener_interpretacion_cumple_ariz(resumen, api_key=None,
                                       modelo=MODELO_GEMINI,
                                       groq_api_key=None):
    """Frase de Ariz con compuerta: sin fenómenos inventados."""
    try:
        if not resumen or not resumen.get('bloques'):
            return None
        llave = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        llave_groq = (groq_api_key
                      or os.environ.get("GROQ_API_KEY") or "").strip()
        if not llave and not llave_groq:
            logger.info("🤖 Cumple Ariz: sin llave GEMINI_API_KEY, se omite")
            return None
        prompt = construir_prompt_cumple_ariz(resumen)

        def verificar(texto):
            motivos = []
            if not validar_interpretacion_cumple_ariz(texto, resumen):
                motivos.append(
                    "no es una frase simple válida (sin números, sin "
                    "tecnicismos y sin felicitar antes de tiempo)")
            norm = _normalizar_verificacion(texto)
            for fenomeno in ("lluvia", "llovera", "viento", "nieve",
                             "tormenta", "frente", "granizo",
                             "niebla", "inundacion"):
                if fenomeno in norm:
                    motivos.append(
                        f"menciona {fenomeno} y eso no está en los "
                        "datos del cumpleaños")
            return motivos

        return _generar_con_compuerta(
            prompt, llave, llave_groq, "Cumple Ariz", verificar,
            modelo=modelo)
    except Exception as e:
        logger.warning(f"🤖 Cumple Ariz: error inesperado ({redactar_secretos(e)})")
        return None


# ---------------------------------------------------------------------------
# Explicación de las alertas en palabras simples
# ---------------------------------------------------------------------------

_PATRON_ETIQUETA_HTML = re.compile(r"<[^>]*>")


def _limpiar_alerta(alerta):
    """Quita las etiquetas HTML de una alerta y compacta espacios."""
    texto = _PATRON_ETIQUETA_HTML.sub("", str(alerta or ""))
    return " ".join(texto.split())


def construir_prompt_alertas(alertas):
    """
    Arma el prompt para explicar las alertas (pura).

    `alertas` es la lista de strings que ya construye main.py
    (títulos con fecha y datos). El prompt las lleva limpias de
    HTML, una por línea.
    """
    alertas = [a for a in (alertas or []) if str(a or "").strip()]
    lineas = ["Alertas meteorológicas vigentes para Tempoal:"]
    for alerta in alertas:
        lineas.append(f"- {_limpiar_alerta(alerta)}")
    lineas.append("")
    lineas.append(
        "Eres el meteorólogo de Protección Civil de Tempoal. Explica "
        "cada alerta en 1 o 2 líneas cortas en español, en palabras "
        "simples: qué significa y qué hacer. Usa SOLO la información "
        "de las alertas de arriba: no inventes nada más. Respeta la "
        "fecha de cada alerta: si es de mañana o después, el frente "
        "viene en camino, nunca digas que ya pasó o que dejó aire "
        "frío antes de esa fecha. No saludes "
        "ni te presentes, solo la explicación.")
    return "\n".join(lineas)


def obtener_explicacion_alertas(alertas, api_key=None, modelo=MODELO_GEMINI,
                                fechas_ventana=None, groq_api_key=None,
                                datos=None, corroboracion=None):
    """
    Explicación de alertas con compuerta: se comprueba contra las
    alertas fuente, los datos locales (si vienen) y el SMN/CONAGUA
    antes de salir; si no pasa, autocorrección Gemini -> Groq.
    """
    try:
        alertas = [a for a in (alertas or []) if str(a or "").strip()]
        if not alertas:
            logger.info("🤖 Alertas: no hay alertas que explicar")
            return None
        llave = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        llave_groq = (groq_api_key
                      or os.environ.get("GROQ_API_KEY") or "").strip()
        if not llave and not llave_groq:
            logger.info("🤖 Alertas: sin llave GEMINI_API_KEY, se omite")
            return None
        if fechas_ventana is None:
            hoy = obtener_hora_mexico().date()
            fechas_ventana = [(hoy + timedelta(days=i)).isoformat()
                              for i in range(7)]
        prompt = construir_prompt_alertas(alertas)
        if datos and (datos.get('daily') or {}).get('time'):
            ctx = contexto_desde_datos(
                datos=datos, corroboracion=corroboracion,
                fase_info=determinar_fase_frente(datos,
                                                 corroboracion),
                fechas_permitidas=fechas_ventana,
                rels_default=[0, 1])
            fuente_ctx = contexto_desde_alertas(alertas)
            ctx['fuente'] = fuente_ctx['fuente']
            ctx['grados_fuente'] = fuente_ctx['grados_fuente']
        else:
            ctx = contexto_desde_alertas(
                alertas, fechas_permitidas=fechas_ventana,
                corroboracion=corroboracion,
                smn_intentado=corroboracion is not None)
        return _generar_con_compuerta(
            prompt, llave, llave_groq, "Alertas",
            lambda t: verificar_texto(t, ctx, publico=False),
            modelo=modelo)
    except Exception as e:
        logger.warning(f"🤖 Alertas: error inesperado ({redactar_secretos(e)})")
        return None
