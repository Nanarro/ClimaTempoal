"""
Módulo de envío de mensajes a Telegram
"""

import requests
import os
from .utils import logger, redactar_secretos

def _detalle_respuesta(response, token):
    """Cuerpo de error recortado y sin secretos, para el log."""
    return redactar_secretos(getattr(response, "text", "") or "",
                             token)[:300]


def _confirmado(response):
    """(confirmado, message_id) ante un HTTP 200.

    Un 200 de Telegram significa que el mensaje YA se aceptó: si el
    cuerpo viene ilegible o sin message_id no se debe reintentar,
    porque reintentar duplica un mensaje ya entregado (auditoría
    28 dic: 200 ilegible reintentaba 3 veces). Solo un ok=False
    explícito cuenta como no enviado.
    """
    try:
        result = response.json()
    except Exception:
        return True, None
    if isinstance(result, dict) and result.get("ok") is False:
        return False, None
    message_id = None
    if isinstance(result, dict):
        message_id = (result.get("result") or {}).get("message_id") \
            if isinstance(result.get("result"), dict) else None
    return True, message_id


def _espera_429(response):
    """Segundos de retry_after de un 429, acotados a 60."""
    try:
        segundos = int(((response.json() or {}).get("parameters")
                        or {}).get("retry_after"))
    except Exception:
        segundos = 5
    return max(1, min(segundos, 60))


def _partir_mensaje(mensaje, limite=4096):
    """Parte un mensaje en trozos <= limite (limite de Telegram),
    cortando por lineas para no romper etiquetas HTML de linea.
    El ejecutivo completo (24 h + semana + alertas) puede pasar de
    4096 y antes Telegram lo rechazaba entero con 400."""
    if len(mensaje) <= limite:
        return [mensaje]
    partes, actual = [], ""
    for linea in mensaje.split("\n"):
        while len(linea) > limite:
            if actual:
                partes.append(actual); actual = ""
            partes.append(linea[:limite]); linea = linea[limite:]
        candidato = linea if not actual else actual + "\n" + linea
        if len(candidato) > limite:
            partes.append(actual); actual = linea
        else:
            actual = candidato
    if actual:
        partes.append(actual)
    return partes


def enviar_mensaje_telegram(mensaje, max_reintentos=3):
    """
    Envía mensaje a Telegram con reintentos automáticos
    
    Args:
        mensaje: Texto del mensaje en formato HTML
        max_reintentos: Número máximo de intentos
        
    Returns:
        bool: True si se envió exitosamente, False si falló
    """
    
    token = os.environ.get('TELEGRAM_TOKEN')
    chat_id = os.environ.get('TELEGRAM_CHAT_ID')
    
    if not token:
        logger.error("❌ TELEGRAM_TOKEN no está configurado")
        return False
    
    if not chat_id:
        logger.error("❌ TELEGRAM_CHAT_ID no está configurado")
        return False
    
    partes = _partir_mensaje(mensaje)
    if len(partes) > 1:
        logger.info(f"📤 Reporte en {len(partes)} partes "
                    "(limite de Telegram)")
        for parte in partes:
            if not enviar_mensaje_telegram(parte, max_reintentos):
                return False
        return True
    logger.info("📤 Enviando reporte al chat configurado...")
    
    url = f"https://api.telegram.org/bot{token.strip()}/sendMessage"
    
    payload = {
        "chat_id": chat_id,
        "text": mensaje,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    
    for intento in range(1, max_reintentos + 1):
        try:
            logger.info(f"📨 Intento {intento}/{max_reintentos}...")
            
            response = requests.post(url, data=payload, timeout=20)
            
            if response.status_code == 200:
                confirmado, message_id = _confirmado(response)
                if confirmado:
                    logger.info("✅ ¡MENSAJE ENVIADO EXITOSAMENTE!")
                    if message_id:
                        logger.info(f"   📊 Message ID: {message_id}")
                    return True
                logger.error("❌ Telegram respondió ok=False: "
                             f"{_detalle_respuesta(response, token)}")
                return False

            elif response.status_code == 400:
                logger.error(f"❌ Error 400 - Solicitud inválida:")
                logger.error(f"   {_detalle_respuesta(response, token)}")
                # No reintentar en errores 400 (problema con el mensaje)
                return False
            
            elif response.status_code == 401:
                logger.error(f"❌ Error 401 - Token inválido")
                logger.error("   Verifica TELEGRAM_TOKEN en GitHub Secrets")
                return False
            
            elif response.status_code == 404:
                logger.error(f"❌ Error 404 - Chat no encontrado")
                logger.error("   Verifica TELEGRAM_CHAT_ID en GitHub Secrets")
                return False
            
            elif response.status_code == 429:
                espera = _espera_429(response)
                logger.warning(f"⚠️  Error 429, Telegram pide esperar "
                               f"{espera} s")
                if intento < max_reintentos:
                    import time
                    time.sleep(espera)

            else:
                logger.warning(
                    f"⚠️  Error {response.status_code}: "
                    f"{_detalle_respuesta(response, token)}")
                if intento < max_reintentos:
                    import time
                    time.sleep(3)

        except requests.ConnectTimeout:
            logger.warning(f"⏱️  Timeout de conexión en intento {intento}")
            if intento < max_reintentos:
                import time
                time.sleep(3)

        except requests.Timeout:
            # Timeout leyendo la respuesta: Telegram pudo haber
            # aceptado ya el mensaje (pasó el 16 nov: llegó pese a
            # los timeouts). Reintentar a ciegas lo duplica; se
            # reporta el fallo y decide quien llama / la
            # verificación externa, no un reintento automático.
            logger.warning(
                f"⏱️  Timeout en intento {intento}: el mensaje pudo "
                "haberse entregado, no se reintenta para no duplicarlo")
            return False

        except requests.RequestException as e:
            logger.error("❌ Error de conexión: "
                         f"{redactar_secretos(e, token)}")
            if intento < max_reintentos:
                import time
                time.sleep(3)

        except Exception as e:
            logger.error("❌ Error inesperado: "
                         f"{redactar_secretos(e, token)}")
            if intento < max_reintentos:
                import time
                time.sleep(3)
    
    logger.error("❌ Todos los intentos de envío fallaron")
    return False

def enviar_foto_telegram(ruta_imagen, caption=None, max_reintentos=3):
    """
    Envía una foto a Telegram con reintentos automáticos.

    Args:
        ruta_imagen: Ruta del archivo de imagen a enviar.
        caption: Texto opcional que acompaña la foto (máx. 1024 caracteres).
        max_reintentos: Número máximo de intentos.

    Returns:
        bool: True si se envió exitosamente, False si falló.
    """
    token = os.environ.get('TELEGRAM_TOKEN')
    chat_id = os.environ.get('TELEGRAM_CHAT_ID')

    if not token:
        logger.error("❌ TELEGRAM_TOKEN no está configurado")
        return False

    if not chat_id:
        logger.error("❌ TELEGRAM_CHAT_ID no está configurado")
        return False

    if not ruta_imagen or not os.path.exists(ruta_imagen):
        logger.error(f"❌ Imagen no encontrada: {ruta_imagen}")
        return False

    logger.info("📤 Enviando foto al chat configurado...")

    url = f"https://api.telegram.org/bot{token.strip()}/sendPhoto"

    payload = {
        "chat_id": chat_id,
        "parse_mode": "HTML",
    }
    if caption:
        # Telegram limita el caption a 1024 caracteres
        payload["caption"] = caption[:1024]

    for intento in range(1, max_reintentos + 1):
        try:
            logger.info(f"🖼️  Intento {intento}/{max_reintentos}...")

            with open(ruta_imagen, 'rb') as foto:
                files = {"photo": foto}
                response = requests.post(url, data=payload, files=files,
                                         timeout=30)

            if response.status_code == 200:
                confirmado, message_id = _confirmado(response)
                if confirmado:
                    logger.info("✅ ¡FOTO ENVIADA EXITOSAMENTE!")
                    if message_id:
                        logger.info(f"   📊 Message ID: {message_id}")
                    return True
                logger.error("❌ Telegram respondió ok=False: "
                             f"{_detalle_respuesta(response, token)}")
                return False

            elif response.status_code in (400, 401, 404):
                logger.error(f"❌ Error {response.status_code} enviando foto:")
                logger.error(f"   {_detalle_respuesta(response, token)}")
                # No reintentar: problema con la solicitud o el token/chat
                return False

            elif response.status_code == 429:
                espera = _espera_429(response)
                logger.warning(f"⚠️  Error 429, Telegram pide esperar "
                               f"{espera} s")
                if intento < max_reintentos:
                    import time
                    time.sleep(espera)

            else:
                logger.warning(
                    f"⚠️  Error {response.status_code}: "
                    f"{_detalle_respuesta(response, token)}")
                if intento < max_reintentos:
                    import time
                    time.sleep(3)

        except requests.ConnectTimeout:
            logger.warning(f"⏱️  Timeout de conexión en intento {intento}")
            if intento < max_reintentos:
                import time
                time.sleep(3)

        except requests.Timeout:
            logger.warning(
                f"⏱️  Timeout en intento {intento}: la foto pudo "
                "haberse entregado, no se reintenta para no duplicarla")
            return False

        except requests.RequestException as e:
            logger.error("❌ Error de conexión: "
                         f"{redactar_secretos(e, token)}")
            if intento < max_reintentos:
                import time
                time.sleep(3)

        except Exception as e:
            logger.error("❌ Error inesperado: "
                         f"{redactar_secretos(e, token)}")
            if intento < max_reintentos:
                import time
                time.sleep(3)

    logger.error("❌ Todos los intentos de envío de foto fallaron")
    return False

def validar_configuracion_telegram():
    """
    Valida que las variables de entorno de Telegram estén configuradas
    """
    token = os.environ.get('TELEGRAM_TOKEN')
    chat_id = os.environ.get('TELEGRAM_CHAT_ID')
    
    errores = []
    
    if not token:
        errores.append("TELEGRAM_TOKEN no está configurado")
    elif len(token.strip()) < 40:
        errores.append("TELEGRAM_TOKEN parece inválido (muy corto)")
    
    if not chat_id:
        errores.append("TELEGRAM_CHAT_ID no está configurado")
    
    if errores:
        for error in errores:
            logger.error(f"❌ {error}")
        return False
    
    logger.info("✅ Configuración de Telegram válida")
    return True