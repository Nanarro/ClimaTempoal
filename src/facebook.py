"""
Publicación best-effort en la página de Facebook de ClimaTempoal.

Solo actúa si existen los secretos FB_PAGE_ID y FB_PAGE_TOKEN en el
entorno (GitHub Secrets). Si faltan o la Graph API falla, se registra
una advertencia y se devuelve False: nunca rompe el envío a Telegram
ni el reporte diario.

El texto que llega aquí ya es el texto público validado (sin
tecnicismos, sin etiquetas de IA); solo se le quitan las etiquetas
HTML de Telegram (<b>, etc.) porque Facebook las mostraría literales.
"""

import hashlib
import html
import json
import os
import re
from pathlib import Path

import requests

from .utils import logger

GRAPH_BASE = "https://graph.facebook.com/v21.0"
TIMEOUT = 30


def configurado():
    """True si están los dos secretos de Facebook en el entorno."""
    return bool(os.environ.get("FB_PAGE_ID", "").strip()
                and os.environ.get("FB_PAGE_TOKEN", "").strip())


def texto_plano(texto):
    """Quita etiquetas HTML de Telegram y deja texto plano legible."""
    if not texto:
        return ""
    plano = re.sub(r"<[^>]+>", "", texto)
    plano = html.unescape(plano)
    return re.sub(r"\n{3,}", "\n\n", plano).strip()


def _post(ruta, data=None, files=None):
    """POST a la Graph API; devuelve el JSON o None si falló."""
    page_id = os.environ["FB_PAGE_ID"].strip()
    token = os.environ["FB_PAGE_TOKEN"].strip()
    url = f"{GRAPH_BASE}/{page_id}/{ruta}"
    payload = dict(data or {})
    payload["access_token"] = token
    try:
        response = requests.post(url, data=payload, files=files,
                                 timeout=TIMEOUT)
    except requests.RequestException as e:
        logger.warning(f"⚠️  Facebook: error de conexión ({e})")
        return None
    if response.status_code != 200:
        # Nunca registrar el token; solo código y mensaje de la API.
        detalle = ""
        try:
            detalle = response.json().get("error", {}).get("message", "")
        except ValueError:
            detalle = response.text[:200]
        logger.warning(
            f"⚠️  Facebook: la API respondió {response.status_code} "
            f"{detalle}".strip())
        return None
    try:
        return response.json()
    except ValueError:
        logger.warning("⚠️  Facebook: respuesta ilegible de la API")
        return None


def publicar_foto(ruta_imagen, caption=None):
    """Publica una foto con caption en la página. Best-effort."""
    if not configurado():
        logger.info("   Facebook sin secretos, se omite la publicación")
        return False
    if not ruta_imagen or not os.path.exists(ruta_imagen):
        logger.warning(f"⚠️  Facebook: imagen no encontrada: {ruta_imagen}")
        return False
    try:
        with open(ruta_imagen, "rb") as foto:
            resultado = _post(
                "photos",
                data={"caption": texto_plano(caption)} if caption else {},
                files={"source": foto},
            )
    except OSError as e:
        logger.warning(f"⚠️  Facebook: no se pudo leer la imagen ({e})")
        return False
    if resultado and (resultado.get("post_id") or resultado.get("id")):
        logger.info("✅ Publicado en Facebook")
        # El id permite enlazar la publicación desde la página
        # para compartir; sigue siendo verdadero para quien llama.
        return resultado.get("post_id") or resultado.get("id")
    return False


def publicar_texto(mensaje):
    """Publica un texto en la página (avisos sin foto). Best-effort."""
    if not configurado():
        logger.info("   Facebook sin secretos, se omite la publicación")
        return False
    texto = texto_plano(mensaje)
    if not texto:
        return False
    resultado = _post("feed", data={"message": texto})
    if resultado and resultado.get("id"):
        logger.info("✅ Publicado en Facebook")
        return resultado["id"]
    return False


# --- Anti-duplicados -------------------------------------------------
# La tarjeta diaria puede dispararse dos veces (reintento del workflow
# o doble disparo); el estado guarda la huella de lo último publicado
# en docs/data/facebook-estado.json para no repetir el mismo post.

def _ruta_estado(base_dir=None):
    base = Path(base_dir) if base_dir else Path(__file__).resolve().parent.parent
    return base / "docs" / "data" / "facebook-estado.json"


def _sin_enlace_compartir(texto):
    """Texto sin la línea «📲 Compártelo: …».

    Esa línea se agregó después: si entrara en la huella, el estado
    guardado por corridas viejas (caption sin enlace) nunca
    coincidiría con el caption nuevo y se republicaría lo mismo.
    """
    plano = texto_plano(texto)
    plano = re.sub(r"(?m)^.*Compártelo:\s*\S+\s*$", "", plano)
    return re.sub(r"\n{3,}", "\n\n", plano).strip()


def _huella(texto):
    return hashlib.sha256(
        _sin_enlace_compartir(texto).encode("utf-8")).hexdigest()


def _leer_estado(base_dir=None):
    ruta = _ruta_estado(base_dir)
    try:
        estado = json.loads(ruta.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return estado if isinstance(estado, dict) else {}


def ya_publicado(clave, texto, base_dir=None):
    """True si `clave` ya se publicó con este mismo texto
    (ignorando la línea del enlace para compartir)."""
    guardado = _leer_estado(base_dir).get(clave)
    if isinstance(guardado, dict):
        guardado = guardado.get("huella")
    return bool(guardado) and guardado == _huella(texto)


def ya_publicada_tarjeta(fecha, base_dir=None):
    """True si la tarjeta de esa fecha ya salió en Facebook.

    La tarjeta diaria es UNA por fecha: la huella es la fecha misma
    (clave tarjeta:<fecha>), no el caption. El caption se redacta
    distinto en cada corrida y ahora además lleva el enlace para
    compartir, así que comparar texto republicaba la tarjeta del
    día en cualquier reintento. Solo se registra en el estado tras
    publicar con éxito, así que si la clave existe, ya salió:
    nunca se duplica, traiga o no post_id el estado viejo.
    """
    guardado = _leer_estado(base_dir).get(f"tarjeta:{fecha}")
    if isinstance(guardado, dict):
        return bool(guardado.get("huella") or guardado.get("post_id"))
    return bool(guardado)


def post_id_publicado(clave, base_dir=None):
    """Id guardado de una publicación ya hecha (para enlazarla
    desde compartir/ aunque esta corrida sea un duplicado)."""
    guardado = _leer_estado(base_dir).get(clave)
    return guardado.get("post_id") if isinstance(guardado, dict) else None


def registrar_publicado(clave, texto, base_dir=None, post_id=None):
    ruta = _ruta_estado(base_dir)
    estado = {}
    if ruta.exists():
        try:
            estado = json.loads(ruta.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            estado = {}
    estado[clave] = {"huella": _huella(texto), "post_id": post_id}
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(estado, ensure_ascii=False, indent=1),
                    encoding="utf-8")


def publicar_tarjeta_diaria(ruta_tarjeta, caption, fecha, base_dir=None):
    """Tarjeta diaria en Facebook, una sola vez por fecha.

    Devuelve el id de la publicación o False. El caption lleva el
    enlace corto para compartir en WhatsApp con vista previa. Si la
    tarjeta de hoy ya salió (aunque el estado viejo no traiga
    post_id y el caption nuevo sea otro o lleve el enlace), no se
    republica jamás: se devuelve el id guardado, o False si no hay,
    y compartir/ apunta a la página en vez de a la publicación.
    """
    from .compartir import texto_con_enlace
    caption = texto_con_enlace(caption or "", sufijo=fecha)
    clave = f"tarjeta:{fecha}"
    if ya_publicada_tarjeta(fecha, base_dir):
        logger.info("   Facebook: tarjeta de hoy ya publicada, se omite")
        # Devuelve el id ya publicado si el estado lo trae:
        # compartir/ se refresca igual (raíz con la tarjeta de hoy)
        # sin duplicar el post. Sin id, compartir/ va a la página.
        return post_id_publicado(clave, base_dir) or False
    post_id = publicar_foto(ruta_tarjeta, caption)
    if post_id:
        try:
            registrar_publicado(clave, caption, base_dir, post_id=post_id)
        except OSError as e:
            logger.warning(f"⚠️  Facebook: no se guardó el estado ({e})")
        return post_id
    return False


def publicar_aviso(mensaje, clave=None, base_dir=None):
    """Aviso urgente en Facebook (texto), sin repetir el mismo aviso.

    Devuelve el id de la publicación o False. El aviso lleva el
    enlace corto para compartir en WhatsApp con vista previa.
    """
    from .compartir import sufijo_aviso, texto_con_enlace
    mensaje = texto_con_enlace(mensaje, sufijo=sufijo_aviso(clave, mensaje))
    if clave and ya_publicado(clave, mensaje, base_dir):
        logger.info("   Facebook: aviso ya publicado, se omite")
        return post_id_publicado(clave, base_dir) or False
    post_id = publicar_texto(mensaje)
    if post_id:
        if clave:
            try:
                registrar_publicado(clave, mensaje, base_dir, post_id=post_id)
            except OSError as e:
                logger.warning(f"⚠️  Facebook: no se guardó el estado ({e})")
        return post_id
    return False


# --- Presentación (about/bio) con el clima del momento -------------
# La nota/burbuja del perfil ("Comparte una canción...") NO se puede
# tocar por API; lo actualizable es la presentación de la página:
# POST /{page-id} con about (corto, límite 100 caracteres según Meta),
# description (largo) y website. Requiere pages_manage_metadata en el
# token; si falta, la API responde error y esto queda en advertencia
# (best-effort, nunca rompe alertas ni Telegram).

SITIO_WEB = "https://nanarro.github.io/ClimaTempoal/"
_CIERRE_PRESENTACION = ("Proyecto comunitario orientado a Protección "
                        "Civil · No es página oficial")

_CONDICIONES = {
    0: ("☀️", "despejado"), 1: ("🌤️", "mayormente despejado"),
    2: ("⛅", "parcialmente nublado"), 3: ("☁️", "nublado"),
    45: ("🌫️", "con niebla"), 48: ("🌫️", "con niebla"),
    51: ("🌦️", "con llovizna"), 53: ("🌧️", "con llovizna"),
    55: ("🌧️", "con llovizna"), 61: ("🌧️", "con lluvia ligera"),
    63: ("🌧️", "con lluvia"), 65: ("⛈️", "con lluvia fuerte"),
    71: ("🌨️", "con nieve"), 73: ("🌨️", "con nieve"),
    75: ("❄️", "con nieve"), 80: ("🌦️", "con chubascos"),
    81: ("⛈️", "con chubascos"), 82: ("⛈️", "con chubascos fuertes"),
    95: ("⛈️", "con tormenta"), 96: ("⛈️", "con tormenta y granizo"),
    99: ("⛈️", "con tormenta y granizo"),
}


def texto_presentacion(temperatura, codigo_clima):
    """(about corto <=100, description larga) en palabras simples."""
    emoji, condicion = _CONDICIONES.get(codigo_clima, ("🌡️", "variable"))
    clima = f"{emoji} Tempoal ahora: {temperatura:.0f}°, {condicion}."
    larga = f"{clima} {_CIERRE_PRESENTACION}"
    corta = larga
    if len(corta) > 100:
        corta = (f"{clima} Proyecto comunitario orientado a "
                 "Protección Civil · No oficial")
    if len(corta) > 100:
        corta = corta[:100].rstrip()
    return corta, larga


def actualizar_presentacion(temperatura, codigo_clima, base_dir=None):
    """Actualiza about/description/website si el clima cambió."""
    if not configurado() or temperatura is None:
        return False
    corta, larga = texto_presentacion(temperatura, codigo_clima)
    if ya_publicado("presentacion", larga, base_dir):
        logger.info("   Facebook: presentación sin cambios, se omite")
        return False
    page_id = os.environ["FB_PAGE_ID"].strip()
    token = os.environ["FB_PAGE_TOKEN"].strip()
    try:
        response = requests.post(
            f"{GRAPH_BASE}/{page_id}",
            data={"about": corta, "description": larga,
                  "website": SITIO_WEB, "access_token": token},
            timeout=TIMEOUT)
    except requests.RequestException as e:
        logger.warning(f"⚠️  Facebook presentación: sin conexión ({e})")
        return False
    if response.status_code != 200:
        detalle = ""
        try:
            detalle = response.json().get("error", {}).get("message", "")
        except ValueError:
            detalle = response.text[:200]
        logger.warning(
            f"⚠️  Facebook presentación: la API respondió "
            f"{response.status_code} {detalle}".strip())
        return False
    try:
        registrar_publicado("presentacion", larga, base_dir)
    except OSError as e:
        logger.warning(f"⚠️  Facebook: no se guardó el estado ({e})")
    logger.info("✅ Presentación de Facebook actualizada con el clima")
    return True
