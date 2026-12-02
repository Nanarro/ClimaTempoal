"""
Panorama semanal estilo MeteoAlert, v2: 10 días en columnas (desde
mañana) con gráfica de LÍNEAS para las temperaturas (máxima en rojo,
mínima en azul, relleno entre ambas), grupos de días (ENTRE SEMANA /
FIN DE SEMANA / PRÓXIMA SEMANA), filas de CIELO (con íconos),
LLUVIA (con barrita), VIENTO y PRESIÓN (par máx/mín), y una línea
de resumen al pie (madrugada más fresca, día más lluvioso, viento
más fuerte).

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

import math
import os
from datetime import date

from PIL import Image, ImageDraw, ImageFont

from .utils import DIAS_ESP, MESES_ESP, logger, obtener_hora_mexico

# Dimensiones: 10 columnas necesitan más ancho que la tarjeta
# (1200 px dejaría las columnas demasiado estrechas para leer).
# La v2 es 100 px más alta que la v1 (780): la gráfica de líneas
# y la línea de resumen al pie necesitan ese espacio.
ANCHO = 1400
ALTO = 880
COLOR_FONDO = (11, 21, 38)
COLOR_TEXTO = (255, 255, 255)
COLOR_TEXTO_SUAVE = (159, 179, 200)
COLOR_BORDE = (42, 63, 95)
COLOR_ACENTO = (214, 38, 61)       # Rojo MeteoAlert
COLOR_REJILLA = (32, 48, 72)
COLOR_FILA = (22, 39, 63)
COLOR_LINEA_MAX = (235, 87, 87)    # Rojo de la línea de máxima
COLOR_LINEA_MIN = (78, 168, 222)   # Azul de la línea de mínima
COLOR_RELLENO = (214, 38, 61, 44)  # Rojo acento al 17% entre líneas
COLOR_ICONO = (159, 179, 200)      # Gris de los íconos de cielo
COLOR_SOL = (242, 201, 76)         # Amarillo sol / rayo
COLOR_ETIQUETA_MAX = (240, 130, 130)
COLOR_ETIQUETA_MIN = (130, 185, 235)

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

# Etiqueta de cielo -> tipo de ícono que se dibuja
ICONOS_CIELO = {
    "Niebla": "niebla",
    "Despejado": "sol",
    "Soleado": "sol",
    "Medio nub.": "nube",
    "Nublado": "nube",
    "Llovizna": "llovizna",
    "Lluvia lig.": "lluvia",
    "Lluvia": "lluvia",
    "Lluvia fuerte": "lluvia",
    "Chubascos": "chubascos",
    "Tormenta": "tormenta",
    "Nieve": "nieve",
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


def _tipo_icono_cielo(etiqueta):
    """Tipo de ícono ('sol', 'nube', 'niebla', ...) o None si no hay."""
    return ICONOS_CIELO.get(etiqueta)


def _texto_presion(dia):
    """
    Par de presión 'máx/mín' (ej. '1007/1002'); si solo hay media,
    ese valor; si no hay nada, '—'.
    """
    pmax = dia.get('presion_max')
    pmin = dia.get('presion_min')
    if pmax is not None and pmin is not None:
        return f"{round(pmax)}/{round(pmin)}"
    if dia.get('presion') is not None:
        return f"{round(dia['presion'])}"
    return "—"


def _grupos_semana(dias):
    """
    Grupos de días para los encabezados de la tabla.

    Agrupa por semana ISO: los días laborables de la primera semana
    son 'ENTRE SEMANA', su fin de semana 'FIN DE SEMANA' y cada
    semana siguiente 'PRÓXIMA SEMANA'. Como el panorama se genera
    en miércoles y empieza el jueves, lo normal es ENTRE SEMANA
    (jue-vie) + FIN DE SEMANA (sáb-dom) + PRÓXIMA SEMANA (lun-sáb).

    Devuelve [(texto, índice_inicio, índice_fin), ...].
    """
    if not dias:
        return []
    semanas = {}
    orden = []
    for i, dia in enumerate(dias):
        fecha = dia.get('fecha')
        if isinstance(fecha, date):
            clave = fecha.isocalendar()[:2]
        else:
            clave = ('sin-fecha', i)
        if clave not in semanas:
            semanas[clave] = []
            orden.append(clave)
        semanas[clave].append(i)
    grupos = []
    for k_i, clave in enumerate(orden):
        idxs = semanas[clave]
        if k_i == 0:
            labor = [i for i in idxs
                     if isinstance(dias[i].get('fecha'), date)
                     and dias[i]['fecha'].weekday() < 5]
            finde = [i for i in idxs
                     if isinstance(dias[i].get('fecha'), date)
                     and dias[i]['fecha'].weekday() >= 5]
            if labor:
                grupos.append(("ENTRE SEMANA", labor[0], labor[-1]))
            if finde:
                grupos.append(("FIN DE SEMANA", finde[0], finde[-1]))
        else:
            grupos.append(("PRÓXIMA SEMANA", idxs[0], idxs[-1]))
    return grupos


def _segmentos_resumen(dias):
    """
    Frases del resumen al pie, como [(texto, es_palabra_clave)].

    MADRUGADAS: la mínima más baja y su día. LLUVIA: el día con
    mayor probabilidad de lluvia. VIENTO: el día con el viento más
    fuerte. Cada frase se omite si no hay datos para ella; si no
    hay ninguna, la lista queda vacía (sin resumen).
    """
    segmentos = []

    def _nombre(fecha):
        return DIAS_ESP.get(fecha.strftime("%A"), "").lower()

    con_min = [d for d in dias
               if isinstance(d.get('fecha'), date)
               and d.get('min') is not None]
    if con_min:
        fria = min(con_min, key=lambda d: d['min'])
        fecha = fria['fecha']
        segmentos.append(("MADRUGADAS: ", True))
        segmentos.append(
            (f"la más fresca será la del {_nombre(fecha)} {fecha.day}, "
             f"con {round(fria['min'])} °C. ", False))
    con_lluvia = [d for d in dias
                  if isinstance(d.get('fecha'), date)
                  and d.get('prob_lluvia') is not None]
    if con_lluvia:
        lluvioso = max(con_lluvia, key=lambda d: d['prob_lluvia'])
        fecha = lluvioso['fecha']
        segmentos.append(("LLUVIA: ", True))
        segmentos.append(
            (f"el día más lluvioso será el {_nombre(fecha)} {fecha.day}, "
             f"con {round(lluvioso['prob_lluvia'])}%. ", False))
    con_viento = [d for d in dias
                  if isinstance(d.get('fecha'), date)
                  and d.get('viento_max') is not None]
    if con_viento:
        ventoso = max(con_viento, key=lambda d: d['viento_max'])
        fecha = ventoso['fecha']
        segmentos.append(("VIENTO: ", True))
        segmentos.append(
            (f"lo más fuerte, {round(ventoso['viento_max'])} km/h "
             f"el {_nombre(fecha)} {fecha.day}.", False))
    return segmentos


def _texto_resumen(dias):
    """El resumen al pie como texto plano (para tests y caption)."""
    return "".join(t for t, _ in _segmentos_resumen(dias)).strip()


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


def _dibujar_nube(draw, cx, cy, w=40, h=26, color=COLOR_ICONO):
    """Nube simple (3 elipses + base recta) centrada en (cx, cy)."""
    x0, y0 = cx - w / 2, cy - h / 2
    draw.ellipse([x0, y0 + h * 0.30, x0 + w * 0.42, y0 + h * 0.95],
                 fill=color)
    draw.ellipse([x0 + w * 0.26, y0, x0 + w * 0.74, y0 + h * 0.72],
                 fill=color)
    draw.ellipse([x0 + w * 0.58, y0 + h * 0.28, x0 + w, y0 + h * 0.95],
                 fill=color)
    draw.rectangle([x0, y0 + h * 0.60, x0 + w, y0 + h * 0.95],
                   fill=color)


def _dibujar_gotas(draw, cx, cy, n=3, largo=9, color=COLOR_LINEA_MIN):
    """Gotas de lluvia bajo la nube: rayitas diagonales."""
    for k in range(n):
        x = cx + (k - (n - 1) / 2) * 13
        draw.line([(x, cy), (x - 2, cy + largo)], fill=color, width=3)


def _dibujar_icono_cielo(draw, cx, cy, etiqueta):
    """
    Ícono de cielo centrado en (cx, cy), en una caja de ~48x40 px.

    Niebla: tres rayas horizontales. Sol: círculo con rayos.
    Nube: nube sola. Llovizna/lluvia/chubascos: nube + gotas.
    Tormenta: nube + rayo. Nieve: nube + puntos.
    """
    tipo = _tipo_icono_cielo(etiqueta)
    if tipo is None:
        return
    if tipo == "niebla":
        for dy in (-11, 0, 11):
            draw.line([(cx - 20, cy + dy), (cx + 20, cy + dy)],
                      fill=COLOR_ICONO, width=3)
        return
    if tipo == "sol":
        draw.ellipse([cx - 9, cy - 11, cx + 9, cy + 7], fill=COLOR_SOL)
        for k in range(8):
            ang = math.radians(k * 45)
            x1 = cx + 13 * math.cos(ang)
            y1 = cy - 2 + 13 * math.sin(ang)
            x2 = cx + 18 * math.cos(ang)
            y2 = cy - 2 + 18 * math.sin(ang)
            draw.line([(x1, y1), (x2, y2)], fill=COLOR_SOL, width=2)
        return
    # Nube base para nube, llovizna, lluvia, chubascos, tormenta, nieve
    _dibujar_nube(draw, cx, cy - 4)
    if tipo == "llovizna":
        _dibujar_gotas(draw, cx, cy + 12, n=2, largo=6)
    elif tipo == "lluvia":
        _dibujar_gotas(draw, cx, cy + 12, n=3, largo=9)
    elif tipo == "chubascos":
        _dibujar_gotas(draw, cx, cy + 12, n=3, largo=12)
    elif tipo == "tormenta":
        draw.polygon([(cx + 3, cy + 8), (cx - 5, cy + 24),
                      (cx, cy + 24), (cx - 3, cy + 36),
                      (cx + 9, cy + 18), (cx + 3, cy + 18)],
                     fill=COLOR_SOL)
    elif tipo == "nieve":
        for k in range(3):
            x = cx + (k - 1) * 13
            draw.ellipse([x - 2, cy + 13, x + 2, cy + 17],
                         fill=COLOR_ICONO)


def _dibujar_resumen(draw, segmentos, x, y, ancho_max):
    """
    Dibuja el resumen al pie con ajuste de líneas: las palabras
    clave (MADRUGADAS:/LLUVIA:/VIENTO:) van en rojo y negrita, el
    resto en blanco normal. Devuelve la altura usada.
    """
    if not segmentos:
        return 0
    fuente = _cargar_fuente(tamano=18)
    fuente_clave = _cargar_fuente(negrita=True, tamano=18)
    palabras = []
    for texto, es_clave in segmentos:
        for palabra in texto.split(" "):
            if palabra:
                palabras.append((palabra, es_clave))
    # Ajuste voraz por palabras
    lineas = [[]]
    ancho_linea = 0
    for palabra, es_clave in palabras:
        fuente_p = fuente_clave if es_clave else fuente
        ancho_p = draw.textlength(palabra + " ", font=fuente_p)
        if ancho_linea + ancho_p > ancho_max and lineas[-1]:
            lineas.append([])
            ancho_linea = 0
        lineas[-1].append((palabra, es_clave))
        ancho_linea += ancho_p
    alto_linea = 27
    for li, linea in enumerate(lineas):
        x_cur = x
        for palabra, es_clave in linea:
            fuente_p = fuente_clave if es_clave else fuente
            color = COLOR_LINEA_MAX if es_clave else COLOR_TEXTO
            draw.text((x_cur, y + li * alto_linea), palabra,
                      font=fuente_p, fill=color)
            x_cur += draw.textlength(palabra + " ", font=fuente_p)
    return len(lineas) * alto_linea


def generar_panorama_semanal(datos_panorama, ruta_salida,
                             rutas_logos=None):
    """
    Dibuja el panorama semanal (v2) y lo guarda como PNG.

    Args:
        datos_panorama: Dict de obtener_datos_panorama ('dias': lista
            de dicts con fecha, max, min, codigo, prob_lluvia,
            viento_max, viento_dir, presion, presion_max,
            presion_min, fuente).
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
        fuente_kicker = _cargar_fuente(negrita=True, tamano=18)
        fuente_titulo = _cargar_fuente(negrita=True, tamano=44)
        fuente_sub = _cargar_fuente(tamano=22)
        draw.text((28, 18), "PANORAMA DE LA SEMANA · TEMPOAL",
                  font=fuente_kicker, fill=COLOR_ACENTO)
        draw.text((28, 42), "La semana en Tempoal",
                  font=fuente_titulo, fill=COLOR_TEXTO)
        rango = _rango_fechas(dias)
        subtitulo = f"{rango} · Tempoal, Veracruz" if rango else \
            "Tempoal, Veracruz"
        draw.text((28, 96), subtitulo, font=fuente_sub,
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
        centros = [x0 + (j + 0.5) * ancho_col for j in range(n)]

        y_grupo = 136
        y_enc_dia = 162
        y_enc_num = 186
        y_chart0 = 248
        y_chart1 = 412
        y_cielo_ini, y_cielo_fin = 448, 516
        y_lluvia_ini, y_lluvia_fin = 522, 590
        y_viento_ini, y_viento_fin = 596, 664
        y_presion_ini, y_presion_fin = 670, 742
        y_resumen = 752
        y_pie = ALTO - 64

        fuente_dia = _cargar_fuente(negrita=True, tamano=19)
        fuente_num = _cargar_fuente(negrita=True, tamano=27)
        fuente_grupo = _cargar_fuente(negrita=True, tamano=17)
        fuente_fila = _cargar_fuente(negrita=True, tamano=21)
        fuente_valor = _cargar_fuente(negrita=True, tamano=28)
        fuente_valor_chico = _cargar_fuente(negrita=True, tamano=19)
        fuente_cielo = _cargar_fuente(tamano=16)
        fuente_hpa = _cargar_fuente(tamano=14)

        # Encabezados de grupo (ENTRE SEMANA / FIN DE SEMANA /
        # PRÓXIMA SEMANA), centrados sobre sus columnas
        for texto, i_ini, i_fin in _grupos_semana(dias):
            cx_grupo = (centros[i_ini] + centros[i_fin]) / 2
            ancho_grupo = centros[i_fin] - centros[i_ini] + ancho_col
            _texto_ajustado(draw, texto, cx_grupo, y_grupo, 17,
                            COLOR_TEXTO_SUAVE, negrita=True,
                            ancho_max=ancho_grupo - 6)

        # Encabezado de cada columna: día corto + número
        for j, dia in enumerate(dias):
            cx = centros[j]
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
            # Separador vertical entre columnas (de los grupos
            # hasta el final de la tabla)
            if j > 0:
                x_sep = x0 + j * ancho_col
                draw.line([x_sep, y_grupo, x_sep, y_presion_fin],
                          fill=COLOR_REJILLA, width=1)

        # --- Gráfica de líneas de temperaturas ---
        # Escala: rango de los datos con 3 °C de aire arriba y abajo
        temps = ([d['max'] for d in dias if d.get('max') is not None]
                 + [d['min'] for d in dias if d.get('min') is not None])
        if temps:
            t_lo = min(temps) - 3
            t_hi = max(temps) + 3

            def _y_temp(t):
                return (y_chart1 - (t - t_lo) / (t_hi - t_lo)
                        * (y_chart1 - y_chart0))

            # Marco de la gráfica
            draw.line([x0, y_chart0, x1, y_chart0],
                      fill=COLOR_REJILLA, width=1)
            draw.line([x0, y_chart1, x1, y_chart1],
                      fill=COLOR_REJILLA, width=1)

            # Relleno entre las dos líneas (rojo acento al 17%):
            # un cuadrilátero por cada par de días consecutivos con
            # máxima y mínima en ambos.
            overlay = Image.new("RGBA", (ANCHO, ALTO), (0, 0, 0, 0))
            draw_ov = ImageDraw.Draw(overlay)
            for j in range(n - 1):
                d0, d1 = dias[j], dias[j + 1]
                if (d0.get('max') is None or d0.get('min') is None
                        or d1.get('max') is None
                        or d1.get('min') is None):
                    continue
                draw_ov.polygon([
                    (centros[j], _y_temp(d0['max'])),
                    (centros[j + 1], _y_temp(d1['max'])),
                    (centros[j + 1], _y_temp(d1['min'])),
                    (centros[j], _y_temp(d0['min'])),
                ], fill=COLOR_RELLENO)
            img = Image.alpha_composite(img.convert("RGBA"),
                                        overlay).convert("RGB")
            draw = ImageDraw.Draw(img)

            # Líneas de máxima (roja) y mínima (azul), con puntos
            for clave, color in (('max', COLOR_LINEA_MAX),
                                 ('min', COLOR_LINEA_MIN)):
                pts = [(centros[j], _y_temp(dias[j][clave]))
                       for j in range(n)
                       if dias[j].get(clave) is not None]
                # Tramos solo entre días consecutivos con dato
                for j in range(n - 1):
                    if (dias[j].get(clave) is None
                            or dias[j + 1].get(clave) is None):
                        continue
                    draw.line([(centros[j], _y_temp(dias[j][clave])),
                               (centros[j + 1],
                                _y_temp(dias[j + 1][clave]))],
                              fill=color, width=3)
                for cx, cy in pts:
                    draw.ellipse([cx - 5, cy - 5, cx + 5, cy + 5],
                                 fill=color)
            # Etiquetas de los valores: máxima arriba del punto,
            # mínima abajo, con el color de temperatura de tarjeta.py
            for j, dia in enumerate(dias):
                if dia.get('max') is not None:
                    _texto_ajustado(
                        draw, f"{round(dia['max'])}°", centros[j],
                        _y_temp(dia['max']) - 26, 20,
                        _color_temperatura(dia['max']), negrita=True,
                        ancho_max=ancho_col - 6)
                if dia.get('min') is not None:
                    _texto_ajustado(
                        draw, f"{round(dia['min'])}°", centros[j],
                        _y_temp(dia['min']) + 10, 20,
                        _color_temperatura(dia['min']), negrita=True,
                        ancho_max=ancho_col - 6)

            # Rótulos laterales de la gráfica
            draw.text((x_etiqueta, y_chart0 + 14), "MÁXIMA",
                      font=fuente_fila, fill=COLOR_ETIQUETA_MAX)
            draw.text((x_etiqueta, y_chart1 - 8), "MÍNIMA",
                      font=fuente_fila, fill=COLOR_ETIQUETA_MIN)

        # --- Filas de datos ---
        # Banda de fondo alternada (CIELO y VIENTO) para leer mejor
        draw.rectangle([x_etiqueta, y_cielo_ini, x1, y_cielo_fin - 4],
                       fill=COLOR_FILA)
        draw.rectangle([x_etiqueta, y_viento_ini, x1, y_viento_fin - 4],
                       fill=COLOR_FILA)
        for etiqueta, y_ini, y_fin in (
                ("CIELO", y_cielo_ini, y_cielo_fin),
                ("LLUVIA", y_lluvia_ini, y_lluvia_fin),
                ("VIENTO", y_viento_ini, y_viento_fin),
                ("PRESIÓN", y_presion_ini, y_presion_fin)):
            y_centro = (y_ini + y_fin) / 2
            bbox = draw.textbbox((0, 0), etiqueta, font=fuente_fila)
            draw.text((x_etiqueta,
                       y_centro - (bbox[3] - bbox[1]) / 2),
                      etiqueta, font=fuente_fila,
                      fill=COLOR_TEXTO_SUAVE)

        for j, dia in enumerate(dias):
            cx = centros[j]
            # CIELO: ícono + etiqueta
            etiqueta = etiqueta_cielo(dia.get('codigo'),
                                      dia.get('prob_lluvia'))
            _dibujar_icono_cielo(draw, cx, y_cielo_ini + 34, etiqueta)
            _texto_ajustado(draw, etiqueta, cx, y_cielo_ini + 56, 16,
                            COLOR_TEXTO, ancho_max=ancho_col - 6)
            # LLUVIA: % coloreado + barrita
            prob = dia.get('prob_lluvia')
            texto = f"{round(prob)}%" if prob is not None else "—"
            _texto_ajustado(draw, texto, cx, y_lluvia_ini + 10, 28,
                            _color_lluvia(prob), negrita=True,
                            ancho_max=ancho_col - 6)
            if prob is not None:
                ancho_barra = 72
                x_barra = cx - ancho_barra / 2
                y_barra = y_lluvia_ini + 56
                draw.rounded_rectangle(
                    [x_barra, y_barra, x_barra + ancho_barra,
                     y_barra + 6], radius=3, fill=COLOR_BORDE)
                ancho_lleno = max(0, round(ancho_barra * prob / 100))
                if ancho_lleno > 0:
                    draw.rounded_rectangle(
                        [x_barra, y_barra, x_barra + ancho_lleno,
                         y_barra + 6], radius=3,
                        fill=_color_lluvia(prob))
            # VIENTO: velocidad + dirección corta
            val = dia.get('viento_max')
            dir_corta = direccion_viento_corta(dia.get('viento_dir'))
            if val is None:
                texto_v = "—"
            elif dir_corta:
                texto_v = f"{round(val)} km/h {dir_corta}"
            else:
                texto_v = f"{round(val)} km/h"
            _texto_ajustado(draw, texto_v, cx,
                            (y_viento_ini + y_viento_fin) / 2 - 13, 19,
                            COLOR_TEXTO, negrita=True,
                            ancho_max=ancho_col - 6)
            # PRESIÓN: par máx/mín + 'hPa' debajo
            texto_p = _texto_presion(dia)
            _texto_ajustado(draw, texto_p, cx, y_presion_ini + 14, 22,
                            COLOR_TEXTO, negrita=True,
                            ancho_max=ancho_col - 6)
            if texto_p != "—":
                _texto_ajustado(draw, "hPa", cx, y_presion_ini + 46, 14,
                                COLOR_TEXTO_SUAVE,
                                ancho_max=ancho_col - 6)

        # --- Resumen al pie ---
        _dibujar_resumen(draw, _segmentos_resumen(dias), 28,
                         y_resumen, ANCHO - 56)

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
