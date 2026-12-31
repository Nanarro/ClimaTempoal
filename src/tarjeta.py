"""
Generación de la tarjeta diaria de pronóstico (imagen) estilo MeteoAlert.

Dibuja con Pillow una tarjeta oscura con 3 paneles (mañana / tarde / noche),
cada uno con foto de fondo protagonista según el clima, temperatura enorme
con color según su valor, sensación térmica al lado, franja de etiqueta al
pie de la foto y tres celdas de datos (lluvia, viento, presión), más la
barra fina de nivel de confianza, un contador discreto de la próxima
festividad y, en diciembre, esferas navideñas en el encabezado.

Fotos en assets/fondos/ (13 de día + 6 de noche). Si falta una foto, el
panel usa el color sólido de siempre: la tarjeta nunca falla por eso.
"""

import os
from datetime import date

from PIL import Image, ImageDraw, ImageFont

from .formato import (
    condicion_bloque,
    etiqueta_bloque,
    nivel_confianza,
    obtener_bloques_diarios,
)
from .utils import DIAS_ESP, MESES_ESP, logger, obtener_hora_mexico

# Carpeta de fotos de fondo (relativa a este archivo: ../assets/fondos)
DIR_FONDOS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "..", "assets", "fondos")

# Equivalente nocturno de cada condición de día (solo existen 6 fotos
# de noche; el resto cae a la más parecida, o a su foto de día)
NOCHE_MAPA = {
    "tormenta": "noche_tormenta",
    "frente_frio": "noche_frente_frio",
    "chubascos": "noche_chubascos",
    "niebla": "noche_niebla",
    "nublado": "noche_nublado",
    "parcialmente_nublado": "noche_nublado",
    "despejado": "noche_despejado",
    "soleado": "noche_despejado",
    "calor": "noche_despejado",
    "calor_extremo": "noche_despejado",
    "viento": "noche_nublado",
    "sequia": "noche_despejado",
    "lluvia": "noche_chubascos",
    "llovizna": "noche_chubascos",
}

# Festividades con contador: (nombre, (mes, día), (mes, día desde el que
# se muestra), día final en que se sigue mostrando; por defecto el mismo
# día del evento). El contador aparece solo dentro de su ventana.
EVENTOS = [
    ("Halloween", (10, 31), (10, 1), (10, 31)),
    ("Día de Muertos", (11, 1), (10, 2), (11, 2)),
    ("Navidad", (12, 25), (12, 1), (12, 25)),
    ("Año Nuevo", (1, 1), (12, 26), (1, 1)),
]

# Dimensiones de la tarjeta
ANCHO = 1200
ALTO = 800

# Paleta (estilo oscuro tipo MeteoAlert)
COLOR_FONDO = (11, 21, 38)
COLOR_PANEL = (22, 39, 63)
COLOR_BORDE_PANEL = (42, 63, 95)
COLOR_TEXTO = (255, 255, 255)
COLOR_TEXTO_SUAVE = (159, 179, 200)
COLOR_ACENTO = (214, 38, 61)       # Rojo MeteoAlert
COLOR_CELDA = (15, 28, 48)         # Celdas de datos bajo la foto
COLOR_CELDA_BORDE = (42, 63, 95)
COLOR_ICONO = (220, 228, 240)      # Íconos pequeños de las celdas
COLOR_LUNA = (226, 232, 240)
COLOR_SOMBRA_TEXTO = (8, 16, 30)   # Contorno oscuro del número sobre la foto
COLOR_CONFIANZA_BAJA = (242, 153, 74)
COLOR_CONFIANZA_MEDIA = (242, 201, 76)
COLOR_CONFIANZA_ALTA = (46, 204, 113)
COLOR_SEGMENTO_VACIO = (52, 68, 92)

# Glifos DejaVu disponibles (sin emoji): sol, nube, paraguas, lluvia, nieve
GLIFOS_CLIMA = {
    0: "☀",    # Despejado
    1: "☀",    # Principalmente despejado
    2: "☁",    # Parcialmente nublado
    3: "☁",    # Nublado
    45: "☁",   # Niebla
    48: "☁",   # Niebla con escarcha
    51: "☂",   # Llovizna ligera
    53: "☂",   # Llovizna moderada
    55: "☔",   # Llovizna densa
    61: "☂",   # Lluvia ligera
    63: "☔",   # Lluvia moderada
    65: "☔",   # Lluvia intensa
    71: "❄",   # Nevada ligera
    73: "❄",   # Nevada moderada
    75: "❄",   # Nevada intensa
    80: "☔",   # Chubascos ligeros
    81: "☔",   # Chubascos moderados
    82: "☔",   # Chubascos violentos
    95: "☔",   # Tormenta
    96: "☔",   # Tormenta con granizo ligero
    99: "☔",   # Tormenta con granizo fuerte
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


# Dirección abreviada para la fila de viento de la tarjeta (espacio corto)
DIRECCION_CORTA = {
    "NORTE": "N", "NORESTE": "NE", "ESTE": "E", "SURESTE": "SE",
    "SUR": "S", "SUROESTE": "SO", "OESTE": "O", "NOROESTE": "NO",
}


def _color_lluvia(prob):
    """Color del % de lluvia, como en MeteoAlert: rojo alto, naranja medio,
    amarillo bajo, blanco muy bajo."""
    if prob is None:
        return COLOR_TEXTO
    if prob >= 70:
        return (235, 87, 87)     # Rojo
    if prob >= 50:
        return (242, 153, 74)    # Naranja
    if prob >= 20:
        return (242, 201, 76)    # Amarillo
    return COLOR_TEXTO


def _color_temperatura(temp):
    """Color del número de temperatura, como en MeteoAlert."""
    if temp is None:
        return COLOR_TEXTO_SUAVE
    if temp < 20:
        return (78, 168, 222)    # Azul (frío/fresco)
    if temp <= 25:
        return (111, 207, 151)   # Verde (templado)
    if temp <= 30:
        return (242, 153, 74)    # Naranja (cálido)
    return (235, 87, 87)         # Rojo (calor)


def _fuente_ajustada(texto, tamano_max, tamano_min, ancho_max,
                    negrita=True):
    """La fuente más grande (entre tamano_max y tamano_min) con la que
    el texto cabe en ancho_max píxeles."""
    tamano = tamano_max
    while tamano > tamano_min:
        fuente = _cargar_fuente(negrita=negrita, tamano=tamano)
        if ImageDraw.Draw(Image.new("RGB", (10, 10))).textlength(
                texto, font=fuente) <= ancho_max:
            return fuente
        tamano -= 1
    return _cargar_fuente(negrita=negrita, tamano=tamano_min)


def _foto_recortada(ruta, ancho, alto):
    """Foto recortada al centro para llenar (ancho x alto) sin deformar.

    Devuelve una imagen RGB o None si no se puede cargar.
    """
    try:
        foto = Image.open(ruta).convert("RGB")
    except Exception as e:
        logger.warning(f"No se pudo cargar el fondo: {e}")
        return None
    escala = max(ancho / foto.width, alto / foto.height)
    foto = foto.resize((round(foto.width * escala),
                        round(foto.height * escala)), Image.LANCZOS)
    x = (foto.width - ancho) // 2
    y = (foto.height - alto) // 2
    return foto.crop((x, y, x + ancho, y + alto))


def _aplicar_degradado_foto(foto):
    """Degradado oscuro suave sobre la foto: arriba para que el número
    se lea, abajo para la franja de etiqueta. El centro queda limpio
    para que la foto se vea."""
    ancho, alto = foto.size
    foto = foto.convert("RGBA")
    velo = Image.new("RGBA", foto.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(velo)
    # Arriba: oscuro que se desvanece hacia el 40% de la altura
    zona_arriba = int(alto * 0.40)
    for y in range(zona_arriba):
        alfa = int(110 * (1 - y / zona_arriba))
        d.line([(0, y), (ancho, y)], fill=(0, 0, 0, alfa))
    # Abajo: transparente hasta el 55%, oscuro hacia el borde inferior
    inicio = int(alto * 0.55)
    for y in range(inicio, alto):
        alfa = int(185 * (y - inicio) / max(alto - inicio, 1))
        d.line([(0, y), (ancho, y)], fill=(0, 0, 0, alfa))
    return Image.alpha_composite(foto, velo)


def _dibujar_franja_etiqueta(foto, etiqueta):
    """Franja oscura translúcida al pie de la foto, con barra roja a la
    izquierda y el texto en blanco en mayúsculas, estilo MeteoAlert."""
    ancho, alto = foto.size
    alto_franja = 38
    y0 = alto - alto_franja
    franja = Image.new("RGBA", (ancho, alto_franja), (0, 0, 0, 165))
    foto.paste(franja, (0, y0), franja)
    d = ImageDraw.Draw(foto)
    d.rectangle([0, y0, 5, alto], fill=COLOR_ACENTO)
    fuente = _fuente_ajustada(etiqueta, 20, 13, ancho - 44)
    d.text((16, y0 + 8), etiqueta, font=fuente, fill=COLOR_TEXTO)


def _icono_gota(draw, cx, y, tam=24):
    """Gota de lluvia dibujada con PIL (círculo + punta)."""
    r = tam // 2
    draw.ellipse([cx - r, y + tam // 3, cx + r, y + tam],
                 fill=COLOR_ICONO)
    draw.polygon([(cx, y), (cx - r, y + tam // 2 + 2),
                  (cx + r, y + tam // 2 + 2)], fill=COLOR_ICONO)


def _icono_viento(draw, cx, y, tam=24):
    """Viento: tres líneas horizontales con un rizo en la punta."""
    ancho = tam
    x0 = cx - ancho // 2
    for i, largo in enumerate((ancho, ancho * 2 // 3, ancho * 5 // 6)):
        yy = y + 3 + i * 7
        draw.line([(x0, yy), (x0 + largo, yy)], fill=COLOR_ICONO, width=2)
        if i == 0:
            draw.arc([x0 + largo - 2, yy - 5, x0 + largo + 8, yy + 5],
                     -90, 90, fill=COLOR_ICONO, width=2)


def _icono_manometro(draw, cx, y, tam=24):
    """Manómetro de presión: semicírculo con aguja y punto central."""
    r = tam // 2
    draw.arc([cx - r, y, cx + r, y + tam], 180, 360,
             fill=COLOR_ICONO, width=2)
    draw.line([(cx, y + r), (cx - r // 2, y + r // 2)],
              fill=COLOR_ICONO, width=2)
    draw.ellipse([cx - 2, y + r - 2, cx + 2, y + r + 2],
                 fill=COLOR_ICONO)


def _dibujar_luna(draw, x, y, r, color_fondo):
    """Luna creciente dibujada con PIL (círculo claro menos un círculo
    del color de fondo desplazado). Se usa de noche, donde el glifo de
    sol no tiene sentido."""
    draw.ellipse([x, y, x + 2 * r, y + 2 * r], fill=COLOR_LUNA)
    draw.ellipse([x + 8, y - 4, x + 2 * r + 8, y + 2 * r - 4],
                 fill=color_fondo)


def _condicion_dia(bloque):
    """Condición de día del bloque.

    Delegado en formato.condicion_bloque: la misma función que usa la
    etiqueta del panel, para que foto y etiqueta nunca se contradigan.
    """
    return condicion_bloque(bloque)


def seleccionar_fondo(bloque):
    """Ruta de la foto de fondo del panel, o None si no existe.

    El panel de noche usa la variante nocturna de la condición.
    """
    condicion = _condicion_dia(bloque)
    if bloque.get('nombre') == 'NOCHE':
        condicion = NOCHE_MAPA.get(condicion, condicion)
    if condicion == "parcialmente_nublado":
        condicion = "nublado"
    ruta = os.path.join(DIR_FONDOS, f"{condicion}.jpg")
    return ruta if os.path.exists(ruta) else None


def texto_cuenta_regresiva(fecha=None):
    """Texto discreto con los días que faltan para la próxima festividad.

    Solo aparece dentro de la ventana de cada evento (p. ej. Navidad se
    muestra desde el 1 de diciembre; Día de Muertos desde 30 días antes).
    Devuelve None fuera de temporada. `fecha` es un date (para pruebas).
    """
    hoy = fecha or obtener_hora_mexico().date()
    mejor = None  # (dias_restantes, nombre, es_hoy)
    for nombre, (m_ev, d_ev), (m_ini, d_ini), (m_fin, d_fin) in EVENTOS:
        for anio in (hoy.year - 1, hoy.year, hoy.year + 1):
            try:
                evento = date(anio, m_ev, d_ev)
                inicio = date(anio, m_ini, d_ini)
                fin = date(anio, m_fin, d_fin)
            except ValueError:
                continue
            # La ventana puede cruzar el año (Año Nuevo: inicio en
            # diciembre del año anterior al evento)
            if inicio > evento:
                inicio = date(anio - 1, m_ini, d_ini)
            if inicio <= hoy <= fin:
                # Día de Muertos dura 2 días: el 2 de noviembre sigue
                # siendo "hoy" aunque el evento empezó el día 1
                dias = max((evento - hoy).days, 0)
                if mejor is None or dias < mejor[0]:
                    mejor = (dias, nombre, dias == 0)
    if mejor is None:
        return None
    dias, nombre, es_hoy = mejor
    if es_hoy:
        if nombre == "Día de Muertos":
            return "Hoy es Día de Muertos"
        return f"¡Hoy es {nombre}!"
    if dias == 1:
        return f"Falta 1 día para {nombre}"
    return f"Faltan {dias} días para {nombre}"


def _dibujar_esferas_navidad(draw):
    """Guirnalda discreta de esferas navideñas colgando del borde superior.

    Solo se dibuja en diciembre, en el hueco del encabezado entre la
    fecha y el logo, para no tapar ningún texto.
    """
    colores = [(214, 38, 61), (46, 204, 113), (242, 201, 76)]
    for i, x in enumerate((740, 810, 880, 950)):
        largo = 12 + (i % 3) * 7
        draw.line([x, 10, x, 10 + largo], fill=(120, 130, 145), width=1)
        draw.ellipse([x - 8, 10 + largo, x + 8, 10 + largo + 16],
                     fill=colores[i % 3], outline=(255, 255, 255))
        draw.ellipse([x - 3, 10 + largo + 3, x + 1, 10 + largo + 7],
                     fill=(255, 255, 255))


def _texto_centrado(draw, x_centro, y, texto, fuente, color):
    """
    Dibuja texto centrado horizontalmente en x_centro.

    Devuelve la coordenada Y de la parte inferior de la tinta, para que
    el siguiente elemento pueda separarse con un espacio real (con el
    ancla por defecto de Pillow, la Y que se pasa es la línea del
    ascendente, no la parte superior de la tinta).
    """
    bbox = draw.textbbox((0, 0), texto, font=fuente)
    ancho = bbox[2] - bbox[0]
    draw.text((x_centro - ancho / 2, y), texto, font=fuente, fill=color)
    return y + bbox[3]


def _fecha_tarjeta():
    """Fecha del día en formato 'MARTES 24 NOVIEMBRE 2026'."""
    ahora = obtener_hora_mexico()
    dia = DIAS_ESP[ahora.strftime("%A")]
    mes = MESES_ESP[ahora.month].upper()
    return f"{dia} {ahora.day} {mes} {ahora.year}"


def generar_tarjeta_diaria(datos, ruta_salida, ruta_logo=None, ensemble=None,
                           rutas_logos=None):
    """
    Genera la tarjeta diaria de pronóstico y la guarda como PNG.

    Args:
        datos: Datos de Open-Meteo (dict con hourly/daily/current).
        ruta_salida: Ruta del PNG a generar.
        ruta_logo: Ruta opcional del logo único a mostrar en el
            encabezado (compatibilidad; se ignora si viene rutas_logos).
        ensemble: Dict opcional de la Ensemble API ECMWF. Si viene, el
            % de lluvia y la barra de confianza son reales (acuerdo
            entre miembros); si no, se usa la heurística de siempre.
        rutas_logos: Lista opcional de logos oficiales (PNG sin fondo)
            a mostrar en el encabezado, de derecha a izquierda: el
            primero queda pegado al borde derecho.
    """
    try:
        if not datos:
            logger.error("Sin datos meteorológicos para generar la tarjeta")
            return None
        bloques = obtener_bloques_diarios(datos, ensemble=ensemble)
        confianza, segmentos = nivel_confianza(bloques)
        color_confianza = {
            "BAJA": COLOR_CONFIANZA_BAJA,
            "MEDIA": COLOR_CONFIANZA_MEDIA,
            "ALTA": COLOR_CONFIANZA_ALTA,
        }[confianza]

        img = Image.new("RGB", (ANCHO, ALTO), COLOR_FONDO)
        draw = ImageDraw.Draw(img)

        # Barra superior de acento
        draw.rectangle([0, 0, ANCHO, 10], fill=COLOR_ACENTO)

        # --- Encabezado ---
        fuente_fecha = _cargar_fuente(negrita=True, tamano=40)
        fuente_sub = _cargar_fuente(tamano=24)
        draw.text((28, 34), _fecha_tarjeta(), font=fuente_fecha,
                  fill=COLOR_TEXTO)
        draw.text((28, 88), "TEMPOAL, VERACRUZ  •  MONITOREO PROTECCIÓN CIVIL",
                  font=fuente_sub, fill=COLOR_TEXTO_SUAVE)

        # Logos oficiales en una tarjetita blanca en la esquina
        # superior derecha: sobre el fondo oscuro no se leían bien,
        # en blanco se ven como en el original. Si no vienen logos,
        # cae al logo único de siempre.
        rutas = (list(rutas_logos) if rutas_logos
                 else ([ruta_logo] if ruta_logo else []))
        logos = []
        for ruta in rutas:
            if not ruta or not os.path.exists(ruta):
                continue
            try:
                logo = Image.open(ruta).convert("RGBA")
                logo.thumbnail((92, 92), Image.LANCZOS)
                logos.append(logo)
            except Exception as e:
                logger.warning(f"No se pudo cargar el logo: {e}")
        if logos:
            pad = 12
            gap = 10
            ancho_tarjetita = (sum(l.width for l in logos)
                               + gap * (len(logos) - 1) + 2 * pad)
            x0 = ANCHO - 28 - ancho_tarjetita
            draw.rounded_rectangle([x0, 20, ANCHO - 28, 132],
                                   radius=12, fill=(255, 255, 255))
            x = ANCHO - 28 - pad
            for logo in logos:
                x -= logo.width
                img.paste(logo, (x, 30), logo)
                x -= gap

        # Línea divisoria
        draw.line([28, 138, ANCHO - 28, 138], fill=COLOR_BORDE_PANEL, width=2)

        # En diciembre, esferas navideñas discretas en el encabezado
        if obtener_hora_mexico().month == 12:
            _dibujar_esferas_navidad(draw)

        # --- Paneles (mañana / tarde / noche) ---
        margen = 24
        ancho_panel = (ANCHO - 2 * margen - 2 * 18) // 3
        y_panel = 158
        alto_panel = 470

        fuente_glifo = _cargar_fuente(tamano=30)
        fuente_chip_horas = _cargar_fuente(negrita=True, tamano=15)
        fuente_temp = _cargar_fuente(negrita=True, tamano=104)
        fuente_st = _cargar_fuente(negrita=True, tamano=46)
        fuente_st_etiqueta = _cargar_fuente(negrita=True, tamano=13)
        fuente_celda_valor = _cargar_fuente(negrita=True, tamano=28)
        fuente_celda_etiqueta = _cargar_fuente(tamano=13)

        for i, bloque in enumerate(bloques):
            x0 = margen + i * (ancho_panel + 18)
            x1 = x0 + ancho_panel

            # Panel con fondo sólido oscuro; encima va la foto
            draw.rounded_rectangle([x0, y_panel, x1, y_panel + alto_panel],
                                   radius=18, fill=COLOR_PANEL)
            draw.rounded_rectangle([x0, y_panel, x1, y_panel + alto_panel],
                                   radius=18, outline=COLOR_BORDE_PANEL,
                                   width=2)

            # Encabezado del panel: glifo (o luna de noche) + nombre +
            # chip con el horario, estilo MeteoAlert
            texto_horas = bloque['horas'].upper()
            chip_ancho = (draw.textlength(texto_horas,
                                          font=fuente_chip_horas) + 20)
            fuente_nombre = _fuente_ajustada(
                bloque['nombre'], 28, 21,
                ancho_panel - 18 - 34 - 12 - chip_ancho - 16)
            y_enc = y_panel + 12
            if (bloque.get('nombre') == 'NOCHE'
                    and bloque.get('codigo') in (0, 1)):
                _dibujar_luna(draw, x0 + 20, y_enc + 3, 11, COLOR_PANEL)
            else:
                glifo = GLIFOS_CLIMA.get(bloque.get('codigo'), "☁")
                draw.text((x0 + 18, y_enc), glifo, font=fuente_glifo,
                          fill=COLOR_TEXTO_SUAVE)
            draw.text((x0 + 56, y_enc + 1), bloque['nombre'],
                      font=fuente_nombre, fill=COLOR_TEXTO)
            draw.rounded_rectangle(
                [x1 - 18 - chip_ancho, y_enc + 2,
                 x1 - 18, y_enc + 28],
                radius=6, outline=COLOR_BORDE_PANEL, width=1)
            _texto_centrado(draw, x1 - 18 - chip_ancho // 2, y_enc + 5,
                            texto_horas, fuente_chip_horas,
                            COLOR_TEXTO_SUAVE)

            # Foto protagonista: llena el panel, solo un degradado
            # suave arriba y abajo para que el texto se lea; la
            # etiqueta va en franja oscura al pie de la foto
            x_foto = x0 + 10
            y_foto = y_panel + 54
            ancho_foto = ancho_panel - 20
            alto_foto = 276
            ruta_fondo = seleccionar_fondo(bloque)
            foto = (_foto_recortada(ruta_fondo, ancho_foto, alto_foto)
                    if ruta_fondo else None)
            if foto is None:
                foto = Image.new("RGB", (ancho_foto, alto_foto),
                                 COLOR_PANEL)
            foto = _aplicar_degradado_foto(foto)
            _dibujar_franja_etiqueta(foto, etiqueta_bloque(bloque))
            mascara = Image.new("L", (ancho_foto, alto_foto), 0)
            ImageDraw.Draw(mascara).rounded_rectangle(
                [0, 0, ancho_foto, alto_foto], radius=12, fill=255)
            img.paste(foto.convert("RGB"), (x_foto, y_foto), mascara)
            draw = ImageDraw.Draw(img)

            # Temperatura enorme sobre la foto + sensación térmica a su
            # lado, ambas con color según su valor, como en MeteoAlert
            temp = bloque.get('temp_media')
            sensacion = bloque.get('sensacion_media')
            texto_temp = f"{temp:.0f}°" if temp is not None else "--°"
            texto_st = (f"{sensacion:.0f}°"
                        if sensacion is not None else "--°")
            bbox_temp = draw.textbbox((0, 0), texto_temp,
                                      font=fuente_temp)
            ancho_temp = bbox_temp[2] - bbox_temp[0]
            x_temp = x_foto + 16
            x_st = x_temp + ancho_temp + 18
            y_temp = y_foto + 12
            draw.text((x_temp, y_temp), texto_temp, font=fuente_temp,
                      fill=_color_temperatura(temp),
                      stroke_width=2, stroke_fill=COLOR_SOMBRA_TEXTO)
            draw.text((x_st, y_temp + 8), "SENSACIÓN",
                      font=fuente_st_etiqueta, fill=COLOR_TEXTO)
            draw.text((x_st, y_temp + 26), "TÉRMICA",
                      font=fuente_st_etiqueta, fill=COLOR_TEXTO)
            draw.text((x_st, y_temp + 44), texto_st, font=fuente_st,
                      fill=_color_temperatura(sensacion),
                      stroke_width=2, stroke_fill=COLOR_SOMBRA_TEXTO)

            # Tres celdas de datos bajo la foto, estilo MeteoAlert:
            # ícono arriba, valor en grande, etiqueta pequeña
            y_celda = y_foto + alto_foto + 8
            alto_celda = 114
            ancho_celda = (ancho_foto - 2 * 8) // 3
            prob = bloque.get('prob_max')
            texto_lluvia = (f"{prob:.0f}%" if prob is not None else "--")
            direccion = bloque.get('viento_dir') or "--"
            direccion_corta = DIRECCION_CORTA.get(direccion, direccion)
            vmin = bloque.get('viento_min')
            vmax = bloque.get('viento_max')
            if vmin is not None and vmax is not None and vmin != vmax:
                rango = f"{vmin:.0f}–{vmax:.0f} km/h"
            elif vmax is not None:
                rango = f"{vmax:.0f} km/h"
            else:
                rango = ""
            fuente_dir = _fuente_ajustada(direccion, 16, 12, 100)
            if draw.textlength(direccion, font=fuente_dir) > 100:
                direccion = direccion_corta
                fuente_dir = _fuente_ajustada(direccion, 16, 12, 100)
            fuente_rango = _fuente_ajustada(rango, 20, 14, 100)
            presion = bloque.get('presion_media')
            texto_presion = (f"{presion:.0f}"
                             if presion is not None else "--")
            celdas = [
                (_icono_gota, [
                    (texto_lluvia, fuente_celda_valor,
                     _color_lluvia(prob), y_celda + 40),
                    ("PROB. LLUVIA", fuente_celda_etiqueta,
                     COLOR_TEXTO_SUAVE, y_celda + 78),
                ]),
                (_icono_viento, [
                    (direccion, fuente_dir, COLOR_TEXTO, y_celda + 40),
                    (rango, fuente_rango, COLOR_TEXTO, y_celda + 64),
                ]),
                (_icono_manometro, [
                    (texto_presion, fuente_celda_valor, COLOR_TEXTO,
                     y_celda + 40),
                    ("MB", fuente_celda_etiqueta, COLOR_TEXTO_SUAVE,
                     y_celda + 78),
                ]),
            ]
            for j, (icono, lineas) in enumerate(celdas):
                x_celda = x_foto + j * (ancho_celda + 8)
                xc_celda = x_celda + ancho_celda // 2
                draw.rounded_rectangle(
                    [x_celda, y_celda,
                     x_celda + ancho_celda, y_celda + alto_celda],
                    radius=10, fill=COLOR_CELDA,
                    outline=COLOR_CELDA_BORDE, width=1)
                icono(draw, xc_celda, y_celda + 10)
                for texto, fuente, color, yy in lineas:
                    _texto_centrado(draw, xc_celda, yy, texto, fuente,
                                    color)

        # --- Barra de nivel de confianza ---
        y_conf = y_panel + alto_panel + 28
        fuente_conf = _cargar_fuente(negrita=True, tamano=22)
        draw.text((28, y_conf), "NIVEL DE CONFIANZA DEL PRONÓSTICO",
                  font=fuente_conf, fill=COLOR_TEXTO_SUAVE)

        seg_ancho, seg_alto, seg_gap = 92, 18, 8
        x_seg = 560
        for s in range(4):
            color = color_confianza if s < segmentos else COLOR_SEGMENTO_VACIO
            draw.rounded_rectangle(
                [x_seg + s * (seg_ancho + seg_gap), y_conf,
                 x_seg + s * (seg_ancho + seg_gap) + seg_ancho,
                 y_conf + seg_alto],
                radius=6, fill=color)

        # Chip con el nivel (BAJA / MEDIA / ALTA)
        fuente_chip = _cargar_fuente(negrita=True, tamano=20)
        bbox = draw.textbbox((0, 0), confianza, font=fuente_chip)
        chip_ancho = (bbox[2] - bbox[0]) + 28
        x_chip = ANCHO - 28 - chip_ancho
        draw.rounded_rectangle([x_chip, y_conf - 2, ANCHO - 28,
                                y_conf + seg_alto + 2],
                               radius=8, fill=color_confianza)
        draw.text((x_chip + 14, y_conf + 1), confianza, font=fuente_chip,
                  fill=(26, 26, 26) if confianza == "MEDIA" else COLOR_TEXTO)

        # --- Pie ---
        fuente_pie = _cargar_fuente(tamano=18)
        hora_gen = obtener_hora_mexico().strftime("%H:%M")
        con_ensemble = any('prob_lluvia_ens' in b for b in bloques)
        fuente_txt = ("Open-Meteo · Ensemble ECMWF" if con_ensemble
                      else "Open-Meteo")
        _texto_centrado(draw, ANCHO // 2, ALTO - 40,
                        f"Fuente: {fuente_txt}  •  Generado {hora_gen} h  •  "
                        f"Protección Civil Tempoal",
                        fuente_pie, COLOR_TEXTO_SUAVE)

        # Contador discreto de la próxima festividad (solo en temporada)
        cuenta = texto_cuenta_regresiva()
        if cuenta:
            fuente_cuenta = _cargar_fuente(tamano=16)
            _texto_centrado(draw, ANCHO // 2, ALTO - 66,
                            f"•  {cuenta}  •",
                            fuente_cuenta, COLOR_TEXTO_SUAVE)

        img.save(ruta_salida, format="PNG")
        logger.info(f"✅ Tarjeta diaria generada: {ruta_salida}")
        return ruta_salida

    except Exception as e:
        logger.error(f"Error generando tarjeta diaria: {e}")
        import traceback
        traceback.print_exc()
        return None
