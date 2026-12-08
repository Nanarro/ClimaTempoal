"""
Tarjeta especial: ¿habrá frío en el cumpleaños de Ariz (29 de diciembre)?

Es un extra ocasional del bot, aparte del reporte de Protección Civil.
No se genera en la corrida diaria: main.py solo la pide cuando el
workflow se dispara con CUMPLE_ARIZ=1.

Datos: ensemble GFS de Open-Meteo (31 miembros, alcance 35 días). A
más de dos semanas no se vende certeza: la tarjeta muestra la mediana
por bloque (mañana/tarde/noche), el rango probable y la distribución
de la mínima de la noche, para que se vea la incertidumbre.
"""

import math
import os
import random
from datetime import date
from statistics import median

from PIL import Image, ImageDraw, ImageFont

from .grafica_navidad import COLORES_RANGO, RANGOS_MINIMA
from .utils import DIAS_ESP, MESES_ESP, logger, obtener_hora_mexico

ANCHO = 1400
ALTO = 1050
COLOR_FONDO = (10, 17, 38)
COLOR_FONDO_2 = (35, 18, 64)
COLOR_PANEL = (20, 34, 66)
COLOR_PANEL_NOCHE = (31, 43, 88)
COLOR_BORDE = (70, 96, 145)
COLOR_TEXTO = (255, 255, 255)
COLOR_SUAVE = (184, 202, 228)
COLOR_DORADO = (255, 205, 72)
COLOR_ROSA = (255, 105, 180)
COLOR_CIAN = (72, 219, 251)
COLOR_VERDE = (80, 230, 170)

BLOQUES = (
    ("manana", "POR LA MAÑANA", 6, 12),
    ("tarde", "TARDE", 12, 18),
    ("noche", "NOCHE", 18, 24),
)


def _fuente(negrita=False, tamano=24):
    nombre = "DejaVuSans-Bold.ttf" if negrita else "DejaVuSans.ttf"
    for ruta in (os.path.join("/usr/share/fonts/truetype/dejavu", nombre),
                 os.path.join(os.path.expanduser("~"), ".fonts", nombre),
                 nombre):
        try:
            return ImageFont.truetype(ruta, tamano)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def fecha_cumple_ariz(hoy=None):
    """Próximo 29 de diciembre desde hoy (hora de México)."""
    hoy = hoy or obtener_hora_mexico().date()
    fecha = date(hoy.year, 12, 29)
    if fecha < hoy:
        fecha = date(hoy.year + 1, 12, 29)
    return fecha


def _claves(datos, variable):
    return [variable] + sorted(
        k for k in (datos or {}) if k.startswith(variable + "_member"))


def _percentil(valores, p):
    if not valores:
        return None
    ordenados = sorted(valores)
    indice = round((len(ordenados) - 1) * p)
    return ordenados[indice]


def _resumen_valores(valores):
    if not valores:
        return None
    return {
        "mediana": round(float(median(valores)), 1),
        "p25": round(float(_percentil(valores, 0.25)), 1),
        "p75": round(float(_percentil(valores, 0.75)), 1),
        "min": round(float(min(valores)), 1),
        "max": round(float(max(valores)), 1),
        "n": len(valores),
    }


def resumir_cumple_ariz(datos_ensemble, hoy=None):
    """Resume el 29 de diciembre desde el ensemble GFS horario.

    Devuelve None si la fecha no está en los datos o ningún miembro
    trae temperatura. Nunca inventa valores.
    """
    hoy = hoy or obtener_hora_mexico().date()
    fecha = fecha_cumple_ariz(hoy)
    hourly = (datos_ensemble or {}).get("hourly") or {}
    tiempos = hourly.get("time") or []
    if not tiempos:
        return None

    bloques = {}
    minimos_noche = []
    for clave, etiqueta, hora_ini, hora_fin in BLOQUES:
        indices = []
        for i, tiempo in enumerate(tiempos):
            texto = str(tiempo)
            if texto[:10] != fecha.isoformat():
                continue
            try:
                hora = int(texto[11:13])
            except (ValueError, IndexError):
                continue
            if hora_ini <= hora < hora_fin:
                indices.append(i)
        if not indices:
            return None

        medias = []
        sensaciones = []
        lluvias = []
        vientos = []
        for miembro in _claves(hourly, "temperature_2m"):
            serie = hourly.get(miembro) or []
            valores = [serie[i] for i in indices
                       if i < len(serie) and serie[i] is not None]
            if valores:
                medias.append(sum(valores) / len(valores))
                if clave == "noche":
                    minimos_noche.append(min(valores))
        for miembro in _claves(hourly, "apparent_temperature"):
            serie = hourly.get(miembro) or []
            valores = [serie[i] for i in indices
                       if i < len(serie) and serie[i] is not None]
            if valores:
                sensaciones.append(sum(valores) / len(valores))
        for miembro in _claves(hourly, "precipitation"):
            serie = hourly.get(miembro) or []
            valores = [serie[i] for i in indices
                       if i < len(serie) and serie[i] is not None]
            if valores:
                lluvias.append(sum(valores))
        for miembro in _claves(hourly, "wind_speed_10m"):
            serie = hourly.get(miembro) or []
            valores = [serie[i] for i in indices
                       if i < len(serie) and serie[i] is not None]
            if valores:
                vientos.append(sum(valores) / len(valores))

        resumen = _resumen_valores(medias)
        if not resumen:
            return None
        resumen.update({
            "clave": clave,
            "etiqueta": etiqueta,
            "sensacion": (round(float(median(sensaciones)), 1)
                          if sensaciones else None),
            "prob_lluvia": (round(100 * sum(v > 0.1 for v in lluvias)
                                  / len(lluvias)) if lluvias else None),
            "viento": (round(float(median(vientos)), 1)
                       if vientos else None),
        })
        bloques[clave] = resumen

    if not minimos_noche:
        return None
    n = len(minimos_noche)
    distribucion = []
    for etiqueta, en_rango in RANGOS_MINIMA:
        cuenta = sum(1 for v in minimos_noche if en_rango(v))
        distribucion.append((etiqueta, round(100 * cuenta / n)))
    mas_probable = max(distribucion, key=lambda par: par[1])

    daily = (datos_ensemble or {}).get("daily") or {}
    indice_dia = None
    for i, tiempo in enumerate(daily.get("time") or []):
        if str(tiempo)[:10] == fecha.isoformat():
            indice_dia = i
            break
    minima_dia = maxima_dia = None
    if indice_dia is not None:
        for variable, destino in (("temperature_2m_min", "minima"),
                                  ("temperature_2m_max", "maxima")):
            valores = []
            for miembro in _claves(daily, variable):
                serie = daily.get(miembro) or []
                if indice_dia < len(serie) and serie[indice_dia] is not None:
                    valores.append(serie[indice_dia])
            if valores:
                if destino == "minima":
                    minima_dia = round(float(median(valores)), 1)
                else:
                    maxima_dia = round(float(median(valores)), 1)

    noche = bloques["noche"]
    prob_frio = round(100 * sum(v <= 15 for v in minimos_noche) / n)
    prob_muy_frio = round(100 * sum(v <= 12 for v in minimos_noche) / n)
    if noche["mediana"] <= 14 or prob_muy_frio >= 50:
        veredicto = "ESA NOCHE SE VE FRÍA"
    elif noche["mediana"] <= 17 or prob_frio >= 35:
        veredicto = "SE VE FRESCO Y PUEDE HACER FRÍO"
    elif noche["mediana"] <= 20:
        veredicto = "SE VE FRESCO, SIN FRÍO FUERTE"
    else:
        veredicto = "ESA NOCHE NO SE VE FRÍA"

    return {
        "fecha": fecha,
        "dias_faltan": (fecha - hoy).days,
        "bloques": bloques,
        "n_miembros": n,
        "minima_noche": _resumen_valores(minimos_noche),
        "distribucion_noche": distribucion,
        "mas_probable_noche": mas_probable,
        "prob_frio": prob_frio,
        "prob_muy_frio": prob_muy_frio,
        "minima_dia": minima_dia,
        "maxima_dia": maxima_dia,
        "veredicto": veredicto,
    }


def _texto_centrado(draw, caja, texto, fuente, fill):
    x0, y0, x1, y1 = caja
    bbox = draw.textbbox((0, 0), texto, font=fuente)
    ancho = bbox[2] - bbox[0]
    alto = bbox[3] - bbox[1]
    draw.text((x0 + (x1 - x0 - ancho) / 2 - bbox[0],
               y0 + (y1 - y0 - alto) / 2 - bbox[1]),
              texto, font=fuente, fill=fill)


def _foto_panel(ruta_foto, ancho, alto):
    try:
        foto = Image.open(ruta_foto).convert("RGB")
    except Exception as e:
        logger.warning(f"Cumple Ariz: no se pudo cargar la foto ({e})")
        return None
    escala = max(ancho / foto.width, alto / foto.height)
    foto = foto.resize((round(foto.width * escala),
                        round(foto.height * escala)), Image.LANCZOS)
    # Recorte ligeramente hacia arriba para cuidar rostro y globos.
    x = (foto.width - ancho) // 2
    y = max(0, int((foto.height - alto) * 0.32))
    return foto.crop((x, y, x + ancho, y + alto))


def _pegar_redondeado(base, foto, xy, radio=34):
    mascara = Image.new("L", foto.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle(
        [0, 0, foto.width, foto.height], radius=radio, fill=255)
    base.paste(foto, xy, mascara)


def _copo(draw, cx, cy, radio, color=(210, 240, 255)):
    for angulo in range(0, 180, 30):
        rad = math.radians(angulo)
        dx, dy = math.cos(rad) * radio, math.sin(rad) * radio
        draw.line([(cx - dx, cy - dy), (cx + dx, cy + dy)],
                  fill=color, width=3)
    draw.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=color)


def _globo(draw, cx, cy, ancho, alto, color):
    draw.ellipse([cx - ancho / 2, cy - alto / 2,
                  cx + ancho / 2, cy + alto / 2], fill=color)
    draw.ellipse([cx - ancho * 0.28, cy - alto * 0.34,
                  cx - ancho * 0.05, cy - alto * 0.08],
                 fill=(255, 255, 255))
    draw.polygon([(cx - 7, cy + alto / 2), (cx + 7, cy + alto / 2),
                  (cx, cy + alto / 2 + 14)], fill=color)
    puntos = []
    for i in range(31):
        puntos.append((cx + math.sin(i / 4.5) * 9,
                       cy + alto / 2 + 14 + i * 3))
    draw.line(puntos, fill=(220, 230, 255), width=2)


def _pastel(draw, cx, cy, escala=1.0):
    ancho = int(150 * escala)
    alto = int(74 * escala)
    draw.rounded_rectangle([cx - ancho / 2, cy, cx + ancho / 2, cy + alto],
                           radius=int(14 * escala), fill=(255, 138, 196))
    draw.rounded_rectangle([cx - ancho / 2, cy, cx + ancho / 2,
                            cy + int(24 * escala)],
                           radius=int(12 * escala), fill=(255, 240, 248))
    for desplazamiento in (-42, 0, 42):
        x = cx + int(desplazamiento * escala)
        draw.rectangle([x - 4, cy - int(48 * escala), x + 4, cy],
                       fill=(255, 255, 255))
        draw.ellipse([x - 8, cy - int(68 * escala),
                      x + 8, cy - int(42 * escala)],
                     fill=(255, 190, 60))


def _decorar(draw, resumen):
    rng = random.Random(2912)
    colores = [COLOR_DORADO, COLOR_ROSA, COLOR_CIAN, COLOR_VERDE,
               (167, 139, 250)]
    for _ in range(150):
        x = rng.randint(490, ANCHO - 25)
        y = rng.randint(18, ALTO - 25)
        color = rng.choice(colores)
        if rng.random() < 0.45:
            draw.ellipse([x, y, x + 6, y + 6], fill=color)
        else:
            draw.line([(x, y), (x + rng.randint(-12, 12),
                                 y + rng.randint(5, 15))],
                      fill=color, width=3)
    _globo(draw, 1308, 112, 74, 96, COLOR_ROSA)
    _globo(draw, 1238, 86, 58, 76, COLOR_CIAN)
    _globo(draw, 1352, 205, 52, 68, COLOR_DORADO)
    if resumen.get("prob_frio", 0) >= 20 or \
            resumen["bloques"]["noche"]["mediana"] <= 18:
        for cx, cy, radio in ((1185, 255, 14), (545, 955, 18),
                              (1320, 930, 22), (1245, 985, 14)):
            _copo(draw, cx, cy, radio)


def generar_tarjeta_cumple_ariz(resumen, ruta_salida, ruta_foto=None):
    """Dibuja la tarjeta especial y devuelve la ruta, o None si falla."""
    try:
        if not resumen or not resumen.get("bloques"):
            return None
        img = Image.new("RGB", (ANCHO, ALTO), COLOR_FONDO)
        draw = ImageDraw.Draw(img, "RGBA")
        for y in range(ALTO):
            mezcla = y / ALTO
            color = tuple(round(COLOR_FONDO[i] * (1 - mezcla) +
                                COLOR_FONDO_2[i] * mezcla)
                          for i in range(3))
            draw.line([(0, y), (ANCHO, y)], fill=color)
        _decorar(draw, resumen)

        # Foto protagonista a la izquierda; sin foto, panel de fiesta.
        foto_caja = (36, 36, 466, 1014)
        foto = _foto_panel(ruta_foto, 430, 978) if ruta_foto else None
        if foto is not None:
            _pegar_redondeado(img, foto, (36, 36))
            draw = ImageDraw.Draw(img, "RGBA")
        else:
            draw.rounded_rectangle(foto_caja, radius=34,
                                   fill=(38, 24, 82),
                                   outline=COLOR_DORADO, width=4)
            _globo(draw, 150, 250, 120, 155, COLOR_ROSA)
            _globo(draw, 300, 205, 100, 132, COLOR_CIAN)
            _globo(draw, 365, 330, 82, 108, COLOR_DORADO)
            _pastel(draw, 251, 650, 1.45)
            _texto_centrado(draw, (70, 790, 432, 850), "ARIZ",
                            _fuente(True, 64), COLOR_TEXTO)
        draw.rounded_rectangle(foto_caja, radius=34,
                               outline=COLOR_DORADO, width=4)
        draw.rounded_rectangle([62, 920, 440, 986], radius=22,
                               fill=(5, 10, 28, 190))
        _texto_centrado(draw, (62, 920, 440, 986), "29 DE DICIEMBRE",
                        _fuente(True, 30), COLOR_TEXTO)

        x = 505
        draw.text((x, 42), "ESPECIAL · TEMPOAL", font=_fuente(True, 25),
                  fill=COLOR_CIAN)
        draw.text((x, 78), "¿HABRÁ FRÍO EN EL", font=_fuente(True, 56),
                  fill=COLOR_TEXTO)
        draw.text((x, 140), "CUMPLE DE ARIZ?", font=_fuente(True, 64),
                  fill=COLOR_DORADO)
        fecha = resumen["fecha"]
        dia = DIAS_ESP.get(fecha.strftime("%A"), "").capitalize()
        mes = MESES_ESP.get(fecha.month, "").lower()
        dias = resumen["dias_faltan"]
        cuenta = "¡ES HOY!" if dias == 0 else f"FALTAN {dias} DÍAS"
        draw.text((x, 222),
                  f"{dia} {fecha.day} de {mes} · {cuenta}",
                  font=_fuente(False, 24), fill=COLOR_SUAVE)

        # Veredicto en pastilla.
        draw.rounded_rectangle([x, 262, 1362, 322], radius=30,
                               fill=(255, 205, 72, 235))
        _texto_centrado(draw, (x, 262, 1362, 322), resumen["veredicto"],
                        _fuente(True, 31), (35, 24, 8))

        # Temperaturas grandes; la noche manda y va más ancha.
        tarjetas = [
            ("manana", x, 345, 255),
            ("tarde", x + 272, 345, 255),
            ("noche", x + 544, 345, 313),
        ]
        for clave, tx, ty, ancho in tarjetas:
            bloque = resumen["bloques"][clave]
            noche = clave == "noche"
            draw.rounded_rectangle(
                [tx, ty, tx + ancho, ty + 252], radius=28,
                fill=COLOR_PANEL_NOCHE if noche else COLOR_PANEL,
                outline=COLOR_DORADO if noche else COLOR_BORDE,
                width=5 if noche else 2)
            _texto_centrado(draw, (tx + 8, ty + 14, tx + ancho - 8, ty + 52),
                            bloque["etiqueta"], _fuente(True, 24),
                            COLOR_DORADO if noche else COLOR_SUAVE)
            temp = f"{round(bloque['mediana'])}°"
            _texto_centrado(draw, (tx + 5, ty + 48, tx + ancho - 5, ty + 150),
                            temp, _fuente(True, 104 if noche else 88),
                            COLOR_TEXTO)
            detalle = (f"entre {round(bloque['p25'])} "
                       f"y {round(bloque['p75'])} grados")
            _texto_centrado(draw, (tx + 8, ty + 154, tx + ancho - 8, ty + 190),
                            detalle, _fuente(False, 20), COLOR_SUAVE)
            lluvia = bloque.get("prob_lluvia")
            texto_lluvia = (f"lluvia {lluvia}%" if lluvia is not None
                            else "lluvia sin dato")
            if noche:
                _texto_centrado(
                    draw, (tx + 8, ty + 192, tx + ancho - 8, ty + 220),
                    texto_lluvia, _fuente(True, 21), COLOR_CIAN)
                _texto_centrado(
                    draw, (tx + 8, ty + 218, tx + ancho - 8, ty + 248),
                    f"lo más frío: {round(resumen['minima_noche']['mediana'])}°",
                    _fuente(True, 20), COLOR_CIAN)
            else:
                _texto_centrado(
                    draw, (tx + 8, ty + 196, tx + ancho - 8, ty + 238),
                    texto_lluvia, _fuente(True, 23), COLOR_SUAVE)

        # Gráfica: distribución de la mínima de la noche.
        gx0, gy0, gx1, gy1 = x, 625, 1362, 928
        draw.rounded_rectangle([gx0, gy0, gx1, gy1], radius=28,
                               fill=(13, 25, 52, 225),
                               outline=COLOR_BORDE, width=2)
        draw.text((gx0 + 26, gy0 + 18),
                  "¿QUÉ TAN FRÍA PUEDE PONERSE LA NOCHE?",
                  font=_fuente(True, 27), fill=COLOR_TEXTO)
        draw.text((gx0 + 26, gy0 + 54),
                  f"15 grados o menos: {resumen['prob_frio']}% · "
                  f"12 grados o menos: {resumen['prob_muy_frio']}%",
                  font=_fuente(False, 23), fill=COLOR_SUAVE)
        pares = resumen["distribucion_noche"]
        etiqueta_top = resumen["mas_probable_noche"][0]
        plot_x0, plot_x1 = gx0 + 34, gx1 - 24
        base_y, tope_y = gy1 - 58, gy0 + 112
        grupo = (plot_x1 - plot_x0) / len(pares)
        escala = max(35, max(pct for _, pct in pares) * 1.25)
        for j, (etiqueta, pct) in enumerate(pares):
            cx = plot_x0 + grupo * (j + 0.5)
            altura = (base_y - tope_y) * pct / escala
            bx0, bx1 = cx - grupo * 0.30, cx + grupo * 0.30
            if altura > 0:
                draw.rounded_rectangle(
                    [round(bx0), round(base_y - altura),
                     round(bx1), base_y],
                    radius=5,
                    fill=COLORES_RANGO[j % len(COLORES_RANGO)])
            if etiqueta == etiqueta_top and altura > 0:
                draw.rounded_rectangle(
                    [round(bx0 - 2), round(base_y - altura - 2),
                     round(bx1 + 2), base_y],
                    radius=6, outline=COLOR_DORADO, width=3)
            _texto_centrado(draw, (cx - grupo / 2, base_y - altura - 34,
                                   cx + grupo / 2, base_y - altura - 4),
                            f"{pct}%", _fuente(True, 19), COLOR_TEXTO)
            etiqueta_visible = {
                "≤0°": "0° o menos",
                "≥21°": "21° o más",
            }.get(etiqueta, etiqueta)
            _texto_centrado(draw, (cx - grupo / 2, base_y + 8,
                                   cx + grupo / 2, base_y + 38),
                            etiqueta_visible,
                            _fuente(False, 15 if len(etiqueta_visible) > 6 else 18),
                            COLOR_DORADO if etiqueta == etiqueta_top
                            else COLOR_SUAVE)
        draw.line([(plot_x0, base_y), (plot_x1, base_y)],
                  fill=COLOR_BORDE, width=2)

        hora = obtener_hora_mexico().strftime("%H:%M")
        if dias == 0:
            aviso = "Es el pronóstico de hoy; aun así, el clima puede cambiar."
        elif dias == 1:
            aviso = "Falta un día; todavía puede cambiar un poco."
        else:
            aviso = (f"Todavía faltan {dias} días, así que esto "
                     "puede cambiar.")
        draw.text((x, 958), aviso,
                  font=_fuente(False, 23), fill=COLOR_SUAVE)
        draw.text((x, 990),
                  f"Datos de Open-Meteo · Hecho a las {hora} · "
                  "Especial aparte de Protección Civil",
                  font=_fuente(False, 20), fill=(145, 165, 198))

        img.save(ruta_salida, format="PNG")
        logger.info(f"✅ Tarjeta cumple Ariz generada: {ruta_salida}")
        return ruta_salida
    except Exception as e:
        logger.error(f"Error generando tarjeta cumple Ariz: {e}")
        import traceback
        traceback.print_exc()
        return None


def generar_caption_cumple_ariz(resumen, interpretacion=None):
    """Caption de Telegram en palabras simples (máx. 1000 caracteres).

    La información importante va escrita de forma directa, sin símbolos
    raros ni palabras técnicas. La frase opcional de Gemini solo puede
    cerrar con un consejo amable; si falta, el texto queda completo.
    """
    if not resumen:
        return "🎂 <b>¿Habrá frío en el cumple de Ariz?</b>"

    bloques = resumen["bloques"]
    fecha = resumen["fecha"]
    dias = resumen["dias_faltan"]
    dia = DIAS_ESP.get(fecha.strftime("%A"), "").lower()
    mes = MESES_ESP.get(fecha.month, "").lower()
    fecha_texto = f"{dia} {fecha.day} de {mes}".strip()

    if dias == 0:
        intro = f"Hoy es {fecha_texto}, el cumple de Ariz. Así se ve el clima:"
        cierre_fecha = "Es el pronóstico de hoy; aun así, el clima puede cambiar."
    elif dias == 1:
        intro = f"Mañana es {fecha_texto}, el cumple de Ariz. Así se ve el clima:"
        cierre_fecha = "Falta un día; todavía puede cambiar un poco."
    else:
        intro = (f"Todavía faltan {dias} días para el cumple de Ariz, "
                 f"el {fecha_texto}. Por ahora, el clima se ve así:")
        cierre_fecha = (f"Como todavía faltan {dias} días, esto puede "
                        "cambiar. Lo seguiremos viendo conforme se acerque "
                        "la fecha.")

    noche = bloques["noche"]["mediana"]
    if noche <= 14 or resumen["prob_muy_frio"] >= 50:
        conclusion = ("En palabras simples: esa noche sí se ve fría. "
                      "Conviene llevar una chamarra abrigadora.")
    elif noche <= 17 or resumen["prob_frio"] >= 35:
        conclusion = ("En palabras simples: se ve fresco y sí puede hacer "
                      "frío. Una chamarra ligera es buena idea.")
    elif noche <= 20:
        conclusion = ("En palabras simples: se ve fresco, pero no un frío "
                      "fuerte. Con una chamarra ligera basta por ahora.")
    else:
        conclusion = ("En palabras simples: no se ve frío esa noche. "
                      "Ropa ligera y, por si acaso, una chamarra delgada.")

    def lluvia_texto(clave):
        valor = bloques[clave].get("prob_lluvia")
        return "sin dato" if valor is None else f"{valor}%"

    lluvias = [bloques[clave].get("prob_lluvia")
               for clave in ("manana", "tarde", "noche")]
    lluvias_conocidas = [valor for valor in lluvias if valor is not None]
    if not lluvias_conocidas:
        frase_lluvia = "De la lluvia todavía no hay un dato claro."
    elif max(lluvias_conocidas) <= 20:
        frase_lluvia = "La lluvia se ve poco probable."
    elif max(lluvias_conocidas) < 50:
        frase_lluvia = "Hay algo de posibilidad de lluvia."
    else:
        frase_lluvia = "Sí hay bastante posibilidad de lluvia."

    lineas = [
        "🎂 <b>¿Habrá frío en el cumple de Ariz?</b>",
        "",
        intro,
        "",
        (f"🌤️ Por la mañana: unos <b>{round(bloques['manana']['mediana'])} "
         "grados</b>."),
        (f"☀️ En la tarde: unos <b>{round(bloques['tarde']['mediana'])} "
         "grados</b>."),
        (f"🌙 En la noche: unos <b>{round(bloques['noche']['mediana'])} "
         "grados</b>, y lo más frío podría ser cerca de "
         f"<b>{round(resumen['minima_noche']['mediana'])} grados</b>."),
        "",
        (f"Hay <b>{resumen['prob_frio']}%</b> de posibilidad de que la "
         "noche baje a 15 grados o menos, y "
         f"<b>{resumen['prob_muy_frio']}%</b> de que baje a 12 grados "
         "o menos."),
        conclusion,
        "",
        (f"{frase_lluvia} Por la mañana {lluvia_texto('manana')}, "
         f"en la tarde {lluvia_texto('tarde')} y en la noche "
         f"{lluvia_texto('noche')}."),
        "",
        cierre_fecha + " 🎈",
    ]

    caption = "\n".join(lineas)
    texto = " ".join(str(interpretacion).split()) if interpretacion else ""
    if texto and len(caption) + len(texto) + 2 <= 1000:
        # La frase amable va antes del aviso de la fecha.
        caption = "\n".join(lineas[:-2] + ["", texto, "", lineas[-1]])
    return caption[:1000]
