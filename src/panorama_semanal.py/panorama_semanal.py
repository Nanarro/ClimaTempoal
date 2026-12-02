"""
Panorama semanal estilo MeteoAlert: una imagen con 10 días en
columnas (desde mañana), con filas de MÁXIMA, MÍNIMA, CIELO,
LLUVIA, VIENTO y PRESIÓN.

Sale cada miércoles junto al reporte diario de las 06:00, como
foto extra en Telegram. Los primeros 7 días vienen del pronóstico
determinista y los días 8-10 del ensemble GFS (31 miembros); por
eso el pie avisa cuántos días son del ensemble.

Estilo oscuro como la tarjeta diaria y la gráfica de Navidad.
Los colores de temperatura y de lluvia son la misma escala que
tarjeta.py (frío azul, templado verde, calor naranja/rojo; lluvia
alta roja, media naranja, baja amarilla).

Best-effort como el resto de imágenes: si faltan datos de un día,
la celda muestra "—" y la imagen sale igual; si no hay días, no
hay imagen (devuelve None) y el reporte diario sigue igual.
"""

import os
from datetime import date

from PIL import Image, ImageDraw, ImageFont

from .utils import DIAS_ESP, MESES_ESP, logger, obtener_hora_mexico

# Dimensiones: 10 columnas necesitan más ancho que la tarjeta
# (1200 px dejaría las columnas demasiado estrechas para leer).
ANCHO = 1400
ALTO = 780
COLOR_FONDO = (11, 21, 38)
COLOR_TEXTO = (255, 255, 255)
COLOR_TEXTO_SUAVE = (159, 179, 200)
COLOR_BORDE = (42, 63, 95)
COLOR_ACENTO = (214, 38, 61)       # Rojo MeteoAlert
COLOR_REJILLA = (32, 48, 72)
COLOR_FILA = (22, 39, 63)

# Logos oficiales (PNG sin fondo) para el encabezado, mismo par
# que la tarjeta diaria. Se resuelven respecto a este archivo para
# que el panorama los lleve sin que main.py tenga que pasarlos.
ALTO_LOGO = 78
RUTAS_LOGOS = [
    os.path.join(os.path.dirname(__file__), "..", "assets", "logos",
                 "proteccion_civil.png"),
    os.path.join(os.path.dirname(__file__), "..", "assets", "logos",
                 "gobierno_municipal.png"),
]

DIAS_CORTO = {
    "Monday": "LUN", "Tuesday": "MAR", "Wednesday": "MIÉ",
    "Thursday": "JUE", "Friday": "VIE", "Saturday": "SÁB",
    "Sunday": "DOM",
}

# Dirección abreviada (misma que tarjeta.py)
DIRECCION_CORTA = {
    "NORTE": "N", "NORESTE": "NE", "ESTE": "E", "SURESTE": "SE",
    "SUR": "S", "SUROESTE": "SO", "OESTE": "O", "NOROESTE": "NO",
}

# Etiqueta corta de cielo por código WMO (determinista)
ETIQUETAS_CIELO = {
    0: "Despejado",
    1: "Soleado",
    2: "Medio nub.",
    3: "Nublado",
    45: "Niebla",
    48: "Niebla",
    51: "Llovizna",
    53: "Llovizna",
    55: "Llovizna",
    61: "Lluvia lig.",
    63: "Lluvia",
    65: "Lluvia fuerte",
    71: "Nieve",
    73: "Nieve",
    75: "Nieve",
    80: "Chubascos",
    81: "Chubascos",
    82: "Chubascos",
    95: "Tormenta",
    96: "Tormenta",
    99: "Tormenta",
}


def _cargar_fuente(negrita=False, tamano=24):
    """Carga DejaVu Sans (presente en ubuntu-latest) o la fuente por defecto."""
    nombre = "DejaVuSans-Bold.ttf" if negrita else "DejaVuSans.ttf"
    candidatos = [
        os.path.join("/usr/share/fonts/truetype/dejavu", nombre),
        os.path.join(os.path.expanduser("~"), ".fonts", nombre),
        nombre,
    ]
    for ruta in candidatos:
        try:
            return ImageFont.truetype(ruta, tamano)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def _color_temperatura(temp):
    """Color del número de temperatura, misma escala que tarjeta.py."""
    if temp is None:
        return COLOR_TEXTO_SUAVE
    if temp < 20:
        return (78, 168, 222)     # Azul (frío/fresco)
    if temp <= 25:
        return (111, 207, 151)    # Verde (templado)
    if temp <= 30:
        return (242, 153, 74)     # Naranja (cálido)
    return (235, 87, 87)          # Rojo (calor)


def _color_lluvia(prob):
    """Color del % de lluvia, misma escala que tarjeta.py."""
    if prob is None:
        return COLOR_TEXTO
    if prob >= 70:
        return (235, 87, 87)      # Rojo
    if prob >= 50:
        return (242, 153, 74)     # Naranja
    if prob >= 20:
        return (242, 201, 76)     # Amarillo
    return COLOR_TEXTO


def direccion_viento_corta(grados):
    """Grados (0-360) a punto cardinal corto (N, NE, E...), o None."""
    if grados is None:
        return None
    sectores = ["NORTE", "NORESTE", "ESTE", "SURESTE",
                "SUR", "SUROESTE", "OESTE", "NOROESTE"]
    idx = int(((float(grados) + 22.5) % 360) // 45)
    return DIRECCION_CORTA[sectores[idx]]


def etiqueta_cielo(codigo, prob_lluvia=None):
    """
    Etiqueta corta de cielo para una celda.

    Con weather_code (días deterministas) se usa el código WMO. Sin
    código (días 8-10 del ensemble GFS, que no trae weather_code),
    se deriva de la probabilidad de lluvia: no es lo mismo que ver
    el cielo, pero es lo que el ensemble sí dice; el pie de la
    imagen avisa que esos días son del ensemble.
    """
    if codigo is not None:
        try:
            return ETIQUETAS_CIELO.get(int(codigo), "Nublado")
        except (ValueError, TypeError):
            return "Nublado"
    if prob_lluvia is None:
        return "—"
    if prob_lluvia >= 60:
        return "Lluvia"
    if prob_lluvia >= 30:
        return "Chubascos"
    if prob_lluvia >= 15:
        return "Nublado"
    return "Despejado"


def _texto_ajustado(draw, texto, x_centro, y, tamano_max, color,
                    negrita=False, ancho_max=None):
    """
    Dibuja un texto centrado, bajando el tamaño de fuente hasta que
    quepa en ancho_max (o hasta 13 px). Devuelve el tamaño usado.
    """
    tamano = tamano_max
    while tamano > 13:
        fuente = _cargar_fuente(negrita=negrita, tamano=tamano)
        bbox = draw.textbbox((0, 0), texto, font=fuente)
        if ancho_max is None or (bbox[2] - bbox[0]) <= ancho_max:
            break
        tamano -= 1
    fuente = _cargar_fuente(negrita=negrita, tamano=tamano)
    bbox = draw.textbbox((0, 0), texto, font=fuente)
    draw.text((x_centro - (bbox[2] - bbox[0]) / 2, y), texto,
              font=fuente, fill=color)
    return tamano


def _rango_fechas(dias):
    """'Miércoles 2 a viernes 11 de diciembre' para el subtítulo."""
    if not dias:
        return ""
    inicio = dias[0].get('fecha')
    fin = dias[-1].get('fecha')
    if not isinstance(inicio, date) or not isinstance(fin, date):
        return ""
    dia_ini = DIAS_ESP.get(inicio.strftime("%A"), "").capitalize()
    dia_fin = DIAS_ESP.get(fin.strftime("%A"), "").capitalize()
    mes_fin = MESES_ESP.get(fin.month, "").lower()
    if inicio.month == fin.month:
        return (f"{dia_ini} {inicio.day} a {dia_fin} {fin.day} "
                f"de {mes_fin}")
    mes_ini = MESES_ESP.get(inicio.month, "").lower()
    return (f"{dia_ini} {inicio.day} de {mes_ini} a {dia_fin} "
            f"{fin.day} de {mes_fin}")


def generar_panorama_semanal(datos_panorama, ruta_salida,
                             rutas_logos=None):
    """
    Dibuja el panorama semanal y lo guarda como PNG.

    Args:
        datos_panorama: Dict de obtener_datos_panorama ('dias': lista
            de dicts con fecha, max, min, codigo, prob_lluvia,
            viento_max, viento_dir, presion, fuente).
        ruta_salida: Ruta del PNG a generar.
        rutas_logos: Lista opcional de logos oficiales (PNG sin fondo)
            para el encabezado. Si es None se usan los dos oficiales
            de assets/logos. Si viene vacía o los archivos faltan,
            el panorama sale igual sin logos (nunca truena por eso).

    Returns:
        str: La ruta del PNG generado, o None si falló o no hay días.
    """
    try:
        dias = (datos_panorama or {}).get('dias') or []
        if not dias:
            logger.warning("Sin días para el panorama semanal")
            return None
        n = len(dias)

        img = Image.new("RGB", (ANCHO, ALTO), COLOR_FONDO)
        draw = ImageDraw.Draw(img)

        # Barra superior de acento
        draw.rectangle([0, 0, ANCHO, 10], fill=COLOR_ACENTO)

        # --- Encabezado ---
        fuente_titulo = _cargar_fuente(negrita=True, tamano=42)
        fuente_sub = _cargar_fuente(tamano=22)
        draw.text((28, 28), "La semana en Tempoal",
                  font=fuente_titulo, fill=COLOR_TEXTO)
        rango = _rango_fechas(dias)
        subtitulo = f"{rango} · Tempoal, Veracruz" if rango else \
            "Tempoal, Veracruz"
        draw.text((28, 82), subtitulo, font=fuente_sub,
                  fill=COLOR_TEXTO_SUAVE)

        # Logos oficiales en una tarjetita blanca en la esquina
        # superior derecha: sobre el fondo oscuro no se leían bien,
        # en blanco se ven como en el original. De derecha a
        # izquierda como en la tarjeta diaria: el primero queda
        # pegado al borde derecho. Cada uno cabe en 78 px de alto.
        # Si falta un archivo, el panorama sale igual sin él.
        rutas = (list(rutas_logos) if rutas_logos is not None
                 else RUTAS_LOGOS)
        logos = []
        for ruta in rutas:
            if not ruta or not os.path.exists(ruta):
                continue
            try:
                logo = Image.open(ruta).convert("RGBA")
                logo.thumbnail((ALTO_LOGO, ALTO_LOGO), Image.LANCZOS)
                logos.append(logo)
            except Exception as e:
                logger.warning(f"No se pudo cargar el logo {ruta}: {e}")
        if logos:
            pad = 10
            gap = 18
            ancho_tarjetita = (sum(l.width for l in logos)
                               + gap * (len(logos) - 1) + 2 * pad)
            x0 = ANCHO - 28 - ancho_tarjetita
            draw.rounded_rectangle([x0, 18, ANCHO - 28, 116],
                                   radius=12, fill=(255, 255, 255))
            x = ANCHO - 28 - pad
            for logo in logos:
                x -= logo.width
                img.paste(logo, (x, 28), logo)
                x -= gap

        draw.line([28, 122, ANCHO - 28, 122], fill=COLOR_BORDE, width=2)

        # --- Geometría de la tabla ---
        x_etiqueta = 28
        ancho_etiqueta = 128
        x0 = x_etiqueta + ancho_etiqueta
        x1 = ANCHO - 28
        ancho_col = (x1 - x0) / n
        # Encabezado de columnas (día + número) y filas
        y_enc_dia = 136
        y_enc_num = 160
        y_tabla = 206
        filas = ["MÁXIMA", "MÍNIMA", "CIELO", "LLUVIA", "VIENTO",
                 "PRESIÓN"]
        alto_fila = 76
        y_pie = ALTO - 64

        fuente_dia = _cargar_fuente(negrita=True, tamano=19)
        fuente_num = _cargar_fuente(negrita=True, tamano=27)
        fuente_fila = _cargar_fuente(negrita=True, tamano=21)
        fuente_valor = _cargar_fuente(negrita=True, tamano=28)
        fuente_valor_chico = _cargar_fuente(negrita=True, tamano=19)

        # Encabezado de cada columna: día corto + número
        for j, dia in enumerate(dias):
            cx = x0 + (j + 0.5) * ancho_col
            fecha = dia.get('fecha')
            if isinstance(fecha, date):
                dia_txt = DIAS_CORTO.get(fecha.strftime("%A"), "—")
                num_txt = str(fecha.day)
            else:
                dia_txt, num_txt = "—", "—"
            _texto_ajustado(draw, dia_txt, cx, y_enc_dia, 19,
                            COLOR_TEXTO_SUAVE, negrita=True,
                            ancho_max=ancho_col - 6)
            _texto_ajustado(draw, num_txt, cx, y_enc_num, 27,
                            COLOR_TEXTO, negrita=True,
                            ancho_max=ancho_col - 6)
            # Separador vertical entre columnas
            if j > 0:
                x_sep = x0 + j * ancho_col
                draw.line([x_sep, y_enc_dia, x_sep, y_tabla
                           + alto_fila * len(filas) - 8],
                          fill=COLOR_REJILLA, width=1)

        # Filas: etiqueta a la izquierda, valores centrados
        for i, fila in enumerate(filas):
            y_fila = y_tabla + i * alto_fila
            y_centro = y_fila + alto_fila / 2
            # Banda de fondo alternada para leer mejor las filas
            if i % 2 == 0:
                draw.rectangle([x_etiqueta, y_fila, x1,
                                y_fila + alto_fila - 4], fill=COLOR_FILA)
            bbox = draw.textbbox((0, 0), fila, font=fuente_fila)
            draw.text((x_etiqueta, y_centro - (bbox[3] - bbox[1]) / 2),
                      fila, font=fuente_fila, fill=COLOR_TEXTO_SUAVE)
            for j, dia in enumerate(dias):
                cx = x0 + (j + 0.5) * ancho_col
                if fila == "MÁXIMA":
                    val = dia.get('max')
                    texto = f"{round(val)}°" if val is not None else "—"
                    _texto_ajustado(draw, texto, cx, y_centro - 17, 28,
                                    _color_temperatura(val), negrita=True,
                                    ancho_max=ancho_col - 6)
                elif fila == "MÍNIMA":
                    val = dia.get('min')
                    texto = f"{round(val)}°" if val is not None else "—"
                    _texto_ajustado(draw, texto, cx, y_centro - 17, 28,
                                    _color_temperatura(val), negrita=True,
                                    ancho_max=ancho_col - 6)
                elif fila == "CIELO":
                    texto = etiqueta_cielo(dia.get('codigo'),
                                           dia.get('prob_lluvia'))
                    _texto_ajustado(draw, texto, cx, y_centro - 12, 18,
                                    COLOR_TEXTO, ancho_max=ancho_col - 6)
                elif fila == "LLUVIA":
                    val = dia.get('prob_lluvia')
                    texto = f"{round(val)}%" if val is not None else "—"
                    _texto_ajustado(draw, texto, cx, y_centro - 17, 28,
                                    _color_lluvia(val), negrita=True,
                                    ancho_max=ancho_col - 6)
                elif fila == "VIENTO":
                    val = dia.get('viento_max')
                    dir_corta = direccion_viento_corta(
                        dia.get('viento_dir'))
                    if val is None:
                        texto = "—"
                    elif dir_corta:
                        texto = f"{round(val)} km/h {dir_corta}"
                    else:
                        texto = f"{round(val)} km/h"
                    _texto_ajustado(draw, texto, cx, y_centro - 13, 19,
                                    COLOR_TEXTO, negrita=True,
                                    ancho_max=ancho_col - 6)
                elif fila == "PRESIÓN":
                    val = dia.get('presion')
                    texto = (f"{round(val)} hPa" if val is not None
                             else "—")
                    _texto_ajustado(draw, texto, cx, y_centro - 13, 19,
                                    COLOR_TEXTO, negrita=True,
                                    ancho_max=ancho_col - 6)

        # --- Pie ---
        fuente_pie = _cargar_fuente(tamano=17)
        hora_gen = obtener_hora_mexico().strftime("%H:%M")
        n_gfs = sum(1 for d in dias if d.get('fuente') == 'gfs')
        draw.text((28, y_pie),
                  f"Fuente: Open-Meteo · Generado {hora_gen} h · "
                  "Protección Civil Tempoal",
                  font=fuente_pie, fill=COLOR_TEXTO_SUAVE)
        if n_gfs:
            draw.text(
                (28, y_pie + 26),
                f"Los últimos {n_gfs} días usan el ensemble GFS "
                "(31 miembros): su cielo se estima por la "
                "probabilidad de lluvia.",
                font=fuente_pie, fill=COLOR_TEXTO_SUAVE)

        img.save(ruta_salida, format="PNG")
        logger.info(f"✅ Panorama semanal generado: {ruta_salida}")
        return ruta_salida

    except Exception as e:
        logger.error(f"Error generando panorama semanal: {e}")
        import traceback
        traceback.print_exc()
        return None
