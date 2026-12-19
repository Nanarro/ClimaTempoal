"""
Página propia para compartir en WhatsApp con vista previa bonita.

Facebook no entrega imagen al compartir una publicación en WhatsApp
(sale el texto genérico sin foto). La solución: cada publicación
incluye un enlace corto a esta página (docs/compartir/index.html en
GitHub Pages), que trae las etiquetas og: con la tarjeta del día
como imagen. Al abrirla, redirige de inmediato a la publicación de
Facebook. Los rastreadores de WhatsApp/Facebook leen las etiquetas
og: (no ejecutan el JavaScript de redirección), así que la vista
previa sale con imagen y la persona llega a Facebook.

Cada día/aviso tiene su propia subpágina (compartir/2026-12-19/,
compartir/aviso-xxxx/) para que WhatsApp no reuse la vista previa
cacheada de ayer y para que un enlace viejo siga llevando a su
publicación, no a la más reciente. La raíz compartir/ siempre
apunta a lo último publicado.

Todo es best-effort: si generar la página falla, se registra una
advertencia y nunca se afecta Telegram ni Facebook.
"""

import hashlib
import json
import html
import re
from pathlib import Path

from .utils import logger

SITIO_WEB = "https://nanarro.github.io/ClimaTempoal/"
URL_COMPARTIR = SITIO_WEB + "compartir/"
PAGINA_FACEBOOK = "https://www.facebook.com/ClimaTempoal"
IMAGEN_DEFECTO = SITIO_WEB + "assets/vista-previa-compartir.jpg"


def _subruta_segura(sufijo):
    if not sufijo:
        return None
    seguro = re.sub(r"[^A-Za-z0-9_-]+", "-", str(sufijo)).strip("-")
    return seguro or None


def enlace_compartir(sufijo=None):
    """Enlace corto para el caption, con subpágina por día/aviso."""
    seguro = _subruta_segura(sufijo)
    return f"{URL_COMPARTIR}{seguro}/" if seguro else URL_COMPARTIR


def texto_con_enlace(texto, sufijo=None):
    """Agrega la línea para compartir si el texto aún no la trae."""
    texto = (texto or "").rstrip()
    if URL_COMPARTIR in texto:
        return texto
    linea = f"📲 Compártelo: {enlace_compartir(sufijo)}"
    return f"{texto}\n\n{linea}" if texto else linea


def sufijo_aviso(clave=None, mensaje=""):
    base = clave or mensaje or "aviso"
    return "aviso-" + hashlib.sha256(
        base.encode("utf-8")).hexdigest()[:8]


def permalink_desde_id(post_id):
    """URL de la publicación desde el id que devuelve la Graph API.

    Las fotos devuelven post_id y el feed id, ambos con forma
    "{page_id}_{post_id}". Si solo hay id de foto, se enlaza la foto.
    """
    if not post_id:
        return PAGINA_FACEBOOK
    texto = str(post_id)
    if "_" in texto:
        pagina, publicacion = texto.split("_", 1)
        if pagina.isdigit() and publicacion.isdigit():
            return f"https://www.facebook.com/{pagina}/posts/{publicacion}/"
    if texto.isdigit():
        return f"https://www.facebook.com/photo/?fbid={texto}"
    return PAGINA_FACEBOOK


def _descripcion(texto, limite=180):
    plano = re.sub(r"<[^>]+>", "", texto or "")
    plano = html.unescape(plano)
    plano = re.sub(r"\s+", " ", plano).strip()
    # Fuera la línea de compartir: no va en la descripción previa.
    plano = re.sub(r"📲 Compártelo: \S+", "", plano).strip()
    if len(plano) > limite:
        plano = plano[:limite].rsplit(" ", 1)[0].rstrip(" ,.;") + "…"
    return plano or ("Pronóstico diario y avisos de clima para "
                     "Tempoal, Veracruz.")


def generar_pagina_compartir(titulo, descripcion, url_imagen,
                             url_destino, base_dir=None, subruta=None):
    """Escribe docs/compartir/index.html (lo último) y, si hay
    subruta, también docs/compartir/<subruta>/index.html para que
    ese enlace quede fijo en su publicación. Ruta raíz o None."""
    try:
        base = (Path(base_dir) if base_dir
                else Path(__file__).resolve().parent.parent)
        carpeta = base / "docs" / "compartir"
        carpeta.mkdir(parents=True, exist_ok=True)
        titulo_e = html.escape(titulo, quote=True)
        descripcion_e = html.escape(descripcion, quote=True)
        imagen_e = html.escape(url_imagen or IMAGEN_DEFECTO, quote=True)
        destino = url_destino or PAGINA_FACEBOOK
        destino_e = html.escape(destino, quote=True)
        destino_js = json.dumps(destino)
        pagina = f"""<!doctype html>
<html lang="es-419">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{titulo_e}</title>
  <meta name="description" content="{descripcion_e}">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="ClimaTempoal">
  <meta property="og:title" content="{titulo_e}">
  <meta property="og:description" content="{descripcion_e}">
  <meta property="og:url" content="{URL_COMPARTIR}">
  <meta property="og:image" content="{imagen_e}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{titulo_e}">
  <meta name="twitter:description" content="{descripcion_e}">
  <meta name="twitter:image" content="{imagen_e}">
  <script>location.replace({destino_js});</script>
</head>
<body>
  <p>Abriendo la publicación de ClimaTempoal en Facebook…</p>
  <p><a href="{destino_e}">Toca aquí si no se abre sola</a></p>
  <p><a href="{SITIO_WEB}">Ver el clima de Tempoal en la web</a></p>
</body>
</html>
"""
        ruta = carpeta / "index.html"
        ruta.write_text(pagina, encoding="utf-8")
        seguro = _subruta_segura(subruta)
        if seguro:
            subcarpeta = carpeta / seguro
            subcarpeta.mkdir(parents=True, exist_ok=True)
            (subcarpeta / "index.html").write_text(
                pagina, encoding="utf-8")
        logger.info("🔗 Página para compartir actualizada")
        return ruta
    except OSError as e:
        logger.warning(f"⚠️  Compartir: no se generó la página ({e})")
        return None


def actualizar_compartir_tarjeta(post_id, caption, entrada_archivo=None,
                                 base_dir=None, fecha=None):
    """Vista previa de la tarjeta diaria con su imagen archivada."""
    url_imagen = IMAGEN_DEFECTO
    if entrada_archivo and entrada_archivo.get("file"):
        url_imagen = SITIO_WEB + entrada_archivo["file"]
    return generar_pagina_compartir(
        "ClimaTempoal · El clima de hoy en Tempoal",
        _descripcion(caption),
        url_imagen,
        permalink_desde_id(post_id),
        base_dir=base_dir,
        subruta=fecha,
    )


def actualizar_compartir_aviso(post_id, mensaje, base_dir=None,
                               clave=None):
    """Vista previa de un aviso urgente (imagen del banner)."""
    return generar_pagina_compartir(
        "ClimaTempoal · Aviso de clima para Tempoal",
        _descripcion(mensaje),
        IMAGEN_DEFECTO,
        permalink_desde_id(post_id),
        base_dir=base_dir,
        subruta=sufijo_aviso(clave, mensaje),
    )
