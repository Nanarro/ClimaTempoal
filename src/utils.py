"""
Utilidades generales del sistema
"""

import logging
import re
import sys
from datetime import datetime
import pytz

# Configuración de logging
def configurar_logging():
    """Configura el sistema de logging"""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout)
        ]
    )
    return logging.getLogger(__name__)

logger = configurar_logging()

# Constantes
DIAS_ESP = {
    "Monday": "LUNES",
    "Tuesday": "MARTES",
    "Wednesday": "MIÉRCOLES",
    "Thursday": "JUEVES",
    "Friday": "VIERNES",
    "Saturday": "SÁBADO",
    "Sunday": "DOMINGO"
}

MESES_ESP = {
    1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril",
    5: "Mayo", 6: "Junio", 7: "Julio", 8: "Agosto",
    9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre"
}

def obtener_hora_mexico():
    """Obtiene la hora actual en zona horaria de México"""
    tz_mexico = pytz.timezone('America/Mexico_City')
    return datetime.now(tz_mexico)

def formatear_fecha_completa():
    """Formatea la fecha en español completo"""
    ahora = obtener_hora_mexico()
    dia_semana = DIAS_ESP[ahora.strftime("%A")]
    dia = ahora.day
    mes = MESES_ESP[ahora.month]
    año = ahora.year
    hora = ahora.strftime("%H:%M")
    
    return f"{dia_semana} {dia} de {mes} de {año} - {hora}"

def validar_datos_api(data, campos_requeridos):
    """Valida que la respuesta de la API tenga los campos necesarios"""
    if not data:
        logger.error("Datos vacíos recibidos")
        return False
    
    for campo in campos_requeridos:
        if campo not in data:
            logger.error(f"Campo requerido '{campo}' no encontrado en datos")
            return False
    
    return True


_PATRONES_SECRETO = (
    # URL de Telegram: /bot<token>/sendMessage (requests incluye la
    # URL completa en el texto de ConnectionError/MaxRetryError).
    (re.compile(r"(bot)[0-9]{5,}:[A-Za-z0-9_-]{10,}"), r"\1***"),
    # Llave de Gemini como ?key=... en la URL (idem en excepciones).
    (re.compile(r"([?&]key=)[^&\s'\")]+"), r"\1***"),
    (re.compile(r"(access_token[\"'=:\s]+)[^&\s'\")]+"), r"\1***"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+"), r"\1***"),
    # Token de bot suelto, sin el prefijo bot.
    (re.compile(r"\b[0-9]{6,}:[A-Za-z0-9_-]{25,}\b"), "***"),
)


def redactar_secretos(texto, *secretos):
    """Texto seguro para el log: sin tokens ni llaves.

    GitHub Actions enmascara los secretos registrados, pero eso no
    cubre logs fuera de Actions ni valores recortados/transformados;
    las excepciones de requests traen la URL completa, y ahí viajan
    el token de Telegram y la llave de Gemini.
    """
    seguro = str(texto)
    for secreto in secretos:
        if secreto and len(str(secreto).strip()) >= 8:
            seguro = seguro.replace(str(secreto).strip(), "***")
    for patron, reemplazo in _PATRONES_SECRETO:
        seguro = patron.sub(reemplazo, seguro)
    return seguro
