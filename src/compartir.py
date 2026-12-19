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
apunta a la tarjeta diaria más actual (su imagen, su texto y su
publicación de Facebook de ese mismo día); al día siguiente la
tarjeta nueva la reemplaza sola. Los avisos urgentes NO pisan la
raíz: solo generan su subpágina.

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


def _fecha_en_raiz(carpeta):
    try:
        texto = (carpeta / "index.html").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r'name="compartir-fecha" content="(\d{4}-\d{2}-\d{2})"', texto)
    return m.group(1) if m else None


def _destino_guardado(ruta_pagina, fecha=None):
    """Destino de redirección ya escrito en una página compartir/
    de esa misma fecha, o None. Sirve para no degradar un permalink
    bueno a la página genérica en una corrida sin post_id."""
    try:
        texto = ruta_pagina.read_text(encoding="utf-8")
    except OSError:
        return None
    if fecha:
        m = re.search(
            r'name="compartir-fecha" content="(\d{4}-\d{2}-\d{2})"', texto)
        if not m or m.group(1) != str(fecha):
            return None
    m = re.search(r'location\.replace\(("[^"]*")\)', texto)
    if not m:
        return None
    try:
        destino = json.loads(m.group(1))
    except ValueError:
        return None
    return destino if destino and destino != PAGINA_FACEBOOK else None


def generar_pagina_compartir(titulo, descripcion, url_imagen,
                             url_destino, base_dir=None, subruta=None,
                             actualizar_raiz=True, fecha=None):
    """Escribe la subpágina docs/compartir/<subruta>/ y, solo si
    actualizar_raiz (tarjeta diaria), también la raíz
    docs/compartir/index.html con esa misma tarjeta/texto/permalink.
    Una fecha vieja nunca degrada una raíz más nueva. Devuelve la
    ruta escrita (raíz si se actualizó, si no la subpágina) o None."""
    try:
        base = (Path(base_dir) if base_dir
                else Path(__file__).resolve().parent.parent)
        carpeta = base / "docs" / "compartir"
        carpeta.mkdir(parents=True, exist_ok=True)
        titulo_e = html.escape(titulo, quote=True)
        descripcion_e = html.escape(descripcion, quote=True)
        imagen_e = html.escape(url_imagen or IMAGEN_DEFECTO, quote=True)
        destino = url_destino or PAGINA_FACEBOOK
        seguro_previo = _subruta_segura(subruta)
        if destino == PAGINA_FACEBOOK and fecha:
            # Sin post_id (estado viejo/duplicado): si la página de
            # hoy ya enlazaba la publicación, conservar ese
            # permalink; solo sin él se apunta a la página.
            candidatas = [carpeta / "index.html"]
            if seguro_previo:
                candidatas.insert(
                    0, carpeta / seguro_previo / "index.html")
            for candidata in candidatas:
                guardado = _destino_guardado(candidata, fecha)
                if guardado:
                    destino = guardado
                    break
        destino_e = html.escape(destino, quote=True)
        destino_js = json.dumps(destino)
        seguro = _subruta_segura(subruta)
        url_pagina = enlace_compartir(seguro)
        fecha_meta = (f'  <meta name="compartir-fecha" content="{fecha}">\n'
                      if fecha else "")
        def _pagina(url_og):
            return f"""<!doctype html>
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
  <meta property="og:url" content="__URL_OG__">
{fecha_meta}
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
""".replace("__URL_OG__", html.escape(url_og, quote=True))
        escrita = None
        if seguro:
            subcarpeta = carpeta / seguro
            subcarpeta.mkdir(parents=True, exist_ok=True)
            escrita = subcarpeta / "index.html"
            escrita.write_text(_pagina(url_pagina), encoding="utf-8")
        if actualizar_raiz:
            fecha_raiz = _fecha_en_raiz(carpeta)
            if fecha and fecha_raiz and fecha < fecha_raiz:
                logger.info("🔗 Compartir: raíz conserva la tarjeta "
                            f"más nueva ({fecha_raiz})")
            else:
                ruta = carpeta / "index.html"
                ruta.write_text(_pagina(URL_COMPARTIR), encoding="utf-8")
                escrita = ruta
        logger.info("🔗 Página para compartir actualizada")
        return escrita
    except OSError as e:
        logger.warning(f"⚠️  Compartir: no se generó la página ({e})")
        return None


def _tarjeta_archivada(base_dir, fecha):
    """Entrada del historial (docs/archive/cards.json): la de esa
    fecha; sin fecha, la más reciente. Si se pidió una fecha y el
    historial aún no la trae, None (mejor el banner que la tarjeta
    de ayer anunciada como la de hoy)."""
    base = (Path(base_dir) if base_dir
            else Path(__file__).resolve().parent.parent)
    try:
        datos = json.loads((base / "docs" / "archive" /
                            "cards.json").read_text(encoding="utf-8"))
        tarjetas = [t for t in datos.get("cards", [])
                    if isinstance(t, dict) and t.get("file")]
    except (OSError, ValueError, AttributeError):
        return None
    if not tarjetas:
        return None
    tarjetas.sort(key=lambda t: str(t.get("sent_at") or
                                    t.get("date") or ""), reverse=True)
    for t in tarjetas:
        if fecha and str(t.get("date")) == str(fecha):
            return t
    return None if fecha else tarjetas[0]


def actualizar_compartir_tarjeta(post_id, caption, entrada_archivo=None,
                                 base_dir=None, fecha=None):
    """Raíz compartir/ + subpágina del día: og:image con la tarjeta
    archivada de ese día, og:title/description con su texto y
    redirección a su publicación de Facebook. La tarjeta de mañana
    reemplaza la raíz sola en su corrida."""
    if not (entrada_archivo and entrada_archivo.get("file")):
        entrada_archivo = _tarjeta_archivada(base_dir, fecha)
    url_imagen = (SITIO_WEB + entrada_archivo["file"]
                  if entrada_archivo and entrada_archivo.get("file")
                  else IMAGEN_DEFECTO)
    titulo = "ClimaTempoal · El clima de hoy en Tempoal"
    if fecha:
        titulo += f" · {fecha}"
    return generar_pagina_compartir(
        titulo,
        _descripcion(caption),
        url_imagen,
        permalink_desde_id(post_id),
        base_dir=base_dir,
        subruta=fecha,
        actualizar_raiz=True,
        fecha=str(fecha) if fecha else None,
    )


def actualizar_compartir_aviso(post_id, mensaje, base_dir=None,
                               clave=None):
    """Vista previa de un aviso urgente (banner), solo su subpágina:
    la raíz compartir/ queda siempre con la tarjeta diaria."""
    return generar_pagina_compartir(
        "ClimaTempoal · Aviso de clima para Tempoal",
        _descripcion(mensaje),
        IMAGEN_DEFECTO,
        permalink_desde_id(post_id),
        base_dir=base_dir,
        subruta=sufijo_aviso(clave, mensaje),
        actualizar_raiz=False,
    )
