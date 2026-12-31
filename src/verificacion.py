"""
Compuerta de verificación de textos públicos de ClimaTempoal.

Pedido de Genaro (22 dic 2026): el texto de la IA no se dispara de
una; primero se comprueba lo que dice contra los datos locales
(Open-Meteo, antier..pasado mañana o la semana) y contra la fuente
oficial mexicana (SMN/CONAGUA: aviso vigente, número de frente,
región Veracruz/Tamaulipas y fenómeno). Si una afirmación concreta
no se sostiene, se devuelve el motivo («dijiste X pero los datos
dicen Y») para que la IA reescriba; nunca se publica sin pasar.

Es determinista (código, no otra IA opinando): solo comprueba
afirmaciones concretas comprobables — fase y número de frente,
lluvia sí/no y su fuerza, viento/norte y calma, temperaturas en
grados citadas, días/fechas, frío/calor extremo, helada, nieve,
niebla, inundación/río, tecnicismos y URLs. Las frases genéricas
de ropa o chamarra no se verifican.
"""

import re
import unicodedata
from datetime import datetime, timedelta

_MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5,
    "junio": 6, "julio": 7, "agosto": 8, "septiembre": 9,
    "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}
_DIAS = {
    "lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3,
    "viernes": 4, "sabado": 5, "domingo": 6,
}
_PATRON_FECHA = re.compile(
    r"(\d{1,2})\s+de\s+(" + "|".join(_MESES) + r")")
_PATRON_GRADOS = re.compile(r"(-?\d{1,2})\s*(?:°|grados?\b)")
_PATRON_ENTRE = re.compile(
    r"entre\s+(-?\d{1,2})\s+y\s+(-?\d{1,2})\s*(?:°|grados?\b)")
_PATRON_FRENTE_NUM = re.compile(
    r"frente(?:\s+frio)?\s*(?:numero|num\.?|n\.?)?\s*(\d{1,2})\b")
_PATRON_AVISO_NUM = re.compile(r"aviso\s*(?:numero|num\.?)?\s*(\d{2,4})\b")

# Afirmaciones de fase de frente (antes vivían en narrador.py).
_PATRON_FRENTE_PASADO = re.compile(
    r"dejo el frente|aire (frio|fresco) que dejo|"
    r"frente[^.]{0,40}ya paso|ya paso[^.]{0,40}frente|"
    r"paso por tempoal|nos dejo el frente|entro (ayer|antier)|"
    # Sinónimos de pasado (auditoría 28 dic 2026): tras el paso,
    # quedó atrás, después del frente, el frente se fue.
    r"tras el paso|despues del paso|paso del frente|"
    r"frente[^.]{0,40}quedo atras|quedo atras[^.]{0,40}frente|"
    r"frente[^.]{0,30}ya se fue|despues del frente|"
    r"frente que paso|frente que ya paso")
_PATRON_FRENTE_FUTURO = re.compile(
    r"viene en camino|en camino el frente|viene el frente|"
    r"frente[^.]{0,40}(viene|llegara|se acerca|esta por llegar)|"
    r"llegara el frente|se acerca el frente|"
    # Sinónimos de futuro (auditoría 28 dic 2026): viene un
    # frente, se aproxima, está por entrar, entrará mañana.
    r"viene (un|otro) frente|se aproxima[^.]{0,30}frente|"
    r"frente[^.]{0,40}(se aproxima|esta por entrar|"
    r"esta por llegar|a punto de entrar|entrara|llegara)|"
    r"(esta por entrar|a punto de entrar)[^.]{0,30}frente|"
    r"(entrara|llegara) (el|un|otro) frente|"
    r"se espera[^.]{0,40}(llegada de )?(un |el )?frente|"
    r"proximo frente|frente en camino")
_PATRON_FRENTE_HOY = re.compile(
    r"frente[^.]{0,40}(entra|llega|esta entrando) hoy|"
    r"(entra|llega) hoy[^.]{0,40}frente|hoy entra el frente|"
    # «hoy está entrando el frente» y presente progresivo sin
    # «hoy»: afirmar que está entrando es fase en_curso.
    r"hoy (esta entrando|esta llegando|entra|llega)"
    r"[^.]{0,30}frente|"
    r"frente[^.]{0,40}(esta entrando|esta llegando)|"
    r"(esta entrando|esta llegando)[^.]{0,30}frente")
# «Frente frío mañana» / «el cambio empieza mañana»: afirma que la
# entrada es mañana. No confundir con «mañana más frío/máxima de
# 20°» (el frío fuerte de mañana tras entrar hoy, correcto) ni con
# «por la mañana». Auditoría 23 dic 2026: aviso 01:09 dijo frente
# mañana cuando el frente 14 ya entraba hoy.
_PATRON_FRENTE_MANANA = re.compile(
    r"frente[^.]{0,30}\bmanana\b(?!\s+(sera|estara|habra))|"
    r"\bmanana\b[^.]{0,30}(entra|llega|viene)[^.]{0,30}frente|"
    r"(cambio|frente|norte)[^.]{0,40}empieza manana|"
    r"empieza manana[^.]{0,40}(cambio|frente|norte)|"
    # «el cambio se empieza a sentir desde mañana jueves» (web
    # 23 dic 2026): la entrada se fecha mañana aunque el frío
    # fuerte de mañana sí sea correcto decirlo.
    r"(cambio|frente|norte|descenso)[^.]{0,50}"
    r"(empieza|comienza|se empieza|se comienza|se siente|"
    r"se sentira|llega|entra)[^.]{0,30}"
    r"(desde|hasta|a partir de) manana|"
    r"(desde|a partir de) manana[^.]{0,40}"
    r"(cambio|frente|norte|descenso)")


def sin_acentos(texto):
    descompuesto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in descompuesto
                   if not unicodedata.combining(c))


def normalizar(texto):
    return sin_acentos(str(texto or "").lower())


def _afirma(patron, normalizado):
    """Match de fase que no esté negado («no viene ningún frente»)."""
    for m in patron.finditer(normalizado):
        antes = normalizado[max(0, m.start() - 14):m.start()]
        if re.search(r"\bno\s+(\w+\s+)?$", antes) \
                or antes.rstrip().endswith("sin"):
            continue
        return True
    return False


def aviso_smn_leido(corroboracion):
    """True solo si el PDF del aviso SMN se leyó de verdad.

    PDF caído/no encontrado con municipal OK devuelve dict con
    aviso_leido=False: eso NO es «el aviso no confirma frente» y
    no se afirma corroboración del aviso (auditoría 28 dic 2026).
    Dicts viejos sin el campo: se infiere de número/fenómenos.
    """
    corr = corroboracion or {}
    if "aviso_leido" in corr:
        return bool(corr.get("aviso_leido"))
    return bool(corr.get("frente_numero")
                or corr.get("numero_aviso")
                or corr.get("fenomenos"))


_INGLES = {
    "the", "and", "will", "with", "today", "tomorrow", "weather",
    "rain", "cold", "warm", "morning", "afternoon", "night",
    "degrees", "expect", "expected", "sunny", "cloudy", "wind",
    "clear", "light", "strong", "chance", "forecast",
}
_ESPANOL = {
    "el", "la", "los", "las", "de", "en", "hoy", "manana", "con",
    "se", "que", "por", "para", "una", "un", "y", "a", "del",
}


def motivos_basura(texto, exigir_largo=True):
    """Basura de IA que nunca sale: HTML, markdown, preámbulos de
    asistente, emoji solo, demasiado corto, inglés evidente."""
    motivos = []
    crudo = str(texto or "")
    norm = normalizar(crudo)
    if re.search(r"</?[a-z][^>]*>|&lt;/?[a-z]", crudo.lower()):
        motivos.append("trae etiquetas HTML; va texto plano, sin "
                       "etiquetas")
    if re.search(r"\*\*|__|```|`[^`]+`|\[[^\]]+\]\([^)]+\)|"
                 r"(?m:^\s*#{1,6}\s)", crudo):
        motivos.append("trae formato markdown; va texto plano, sin "
                       "asteriscos ni títulos")
    if re.search(
            r"^[\s¡!]*(claro|por supuesto|desde luego|con gusto|"
            r"aqui tienes|aqui esta|a continuacion)\b", norm) \
            or re.search(
                r"como (modelo de lenguaje|asistente)|"
                r"espero que [^.]{0,15}ayude|"
                r"no dudes en preguntar|si necesitas algo mas|"
                r"segun los datos proporcionados|"
                r"basandome en los datos", norm):
        motivos.append("trae preámbulo de asistente; va solo el "
                       "pronóstico, sin saludos ni «aquí tienes»")
    palabras = re.findall(r"[a-zñ]+", norm)
    if not palabras:
        motivos.append("no trae texto, solo emoji o símbolos")
    elif exigir_largo and (len(palabras) < 4
                           or sum(len(p) for p in palabras) < 20):
        motivos.append("texto demasiado corto para publicar; "
                       "escribe el pronóstico completo en palabras")
    ingles = [p for p in palabras if p in _INGLES]
    espanol = [p for p in palabras if p in _ESPANOL]
    if len(set(ingles)) >= 3 and len(espanol) <= len(ingles) + 1:
        motivos.append("está en inglés; el texto va en español "
                       "para la gente de Tempoal")
    return motivos


def fase_contradice_texto(normalizado, fase_frente,
                          residual_previo=False,
                          exigir_mencion=True):
    """True si el texto afirma una fase de frente contraria a la real."""
    if not fase_frente:
        return False
    dice_pasado = _afirma(_PATRON_FRENTE_PASADO, normalizado)
    dice_futuro = _afirma(_PATRON_FRENTE_FUTURO, normalizado)
    dice_hoy = _afirma(_PATRON_FRENTE_HOY, normalizado)
    dice_manana = _afirma(_PATRON_FRENTE_MANANA, normalizado)
    # Sin evidencia local no se afirma ninguna fase: ni que viene,
    # ni que entra hoy/mañana, ni que ya pasó (28 dic 2026).
    if fase_frente == "sin_evidencia" and (
            dice_futuro or dice_hoy or dice_manana):
        return True
    if (fase_frente in ("futura", "en_curso", "sin_evidencia")
            and dice_pasado and not residual_previo):
        return True
    if fase_frente == "futura" and residual_previo and not dice_futuro:
        return True
    if fase_frente in ("pasada", "en_curso") and dice_futuro:
        return True
    if fase_frente in ("futura", "pasada") and dice_hoy:
        return True
    if fase_frente in ("en_curso", "pasada") and dice_manana:
        return True
    if exigir_mencion and fase_frente in ("futura", "en_curso") \
            and "frente" not in normalizado:
        return True
    return False


def _num(valor):
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _es_norte(grados):
    g = _num(grados)
    return g is not None and (g >= 315 or g <= 45)


def _fila_dia(daily, i):
    def v(clave):
        arr = (daily or {}).get(clave) or []
        return _num(arr[i]) if i < len(arr) else None
    tiempos = (daily or {}).get('time') or []
    return {
        'fecha': tiempos[i] if i < len(tiempos) else None,
        'tmax': v('temperature_2m_max'),
        'tmin': v('temperature_2m_min'),
        'tmax_sens': v('apparent_temperature_max'),
        'tmin_sens': v('apparent_temperature_min'),
        'lluvia': v('precipitation_sum'),
        'prob': v('precipitation_probability_max'),
        'rafagas': v('wind_gusts_10m_max'),
        'viento': v('wind_speed_10m_max'),
        'direccion': v('wind_direction_10m_dominant'),
        'codigo': v('weather_code'),
        'uv': v('uv_index_max'),
        'temps': set(),
    }


def contexto_desde_datos(datos=None, daily=None, corroboracion=None,
                         fase_info=None, eventos=None,
                         fechas_permitidas=None, rels_default=None,
                         smn_intentado=True):
    """
    Contexto de verificación desde datos Open-Meteo.

    `datos` completo (daily desde hoy + daily_previos antier/ayer +
    hourly + current) o `daily` pelón desde hoy (semana: rel 0..6).
    `corroboracion` es el dict del SMN o None si no respondió.
    """
    datos = datos or {}
    daily = daily or datos.get('daily') or {}
    tiempos = list(daily.get('time') or [])
    hoy = datos.get('fecha_hoy') or (
        (datos.get('current') or {}).get('time') or '')[:10]
    idx_hoy = tiempos.index(hoy) if hoy and hoy in tiempos else 0
    fecha_hoy = tiempos[idx_hoy] if idx_hoy < len(tiempos) else hoy
    dias = {}
    for rel in range(-2, 8):
        i = idx_hoy + rel
        if 0 <= i < len(tiempos):
            dias[rel] = _fila_dia(daily, i)
    previos = datos.get('daily_previos') or {}
    for i, fecha in enumerate(previos.get('time') or []):
        try:
            rel = (datetime.strptime(fecha, "%Y-%m-%d")
                   - datetime.strptime(fecha_hoy, "%Y-%m-%d")).days
        except (ValueError, TypeError):
            continue
        if rel in (-2, -1):
            dias[rel] = _fila_dia(previos, i)
    # Hourly: temperaturas citables y máximos por fecha.
    hourly = datos.get('hourly') or {}
    por_fecha = {d['fecha']: d for d in dias.values() if d['fecha']}
    for i, t in enumerate(hourly.get('time') or []):
        dia = por_fecha.get(str(t)[:10])
        if not dia:
            continue
        for clave in ('temperature_2m', 'apparent_temperature'):
            arr = hourly.get(clave) or []
            if i < len(arr) and _num(arr[i]) is not None:
                dia['temps'].add(round(_num(arr[i])))
        for clave, campo in (('precipitation_probability', 'prob'),
                             ('wind_gusts_10m', 'rafagas')):
            arr = hourly.get(clave) or []
            if i < len(arr) and _num(arr[i]) is not None:
                actual = dia.get(campo)
                dia[campo] = max(actual or 0, _num(arr[i]))
    # Bloques mañana/tarde/noche por fecha: el grado que muestra
    # la tarjeta/web en cada bloque es la media del bloque
    # (formato.resumir_bloque), no la máxima horaria del mediodía.
    _bloques_horas = {'madrugada': (0, 6), 'manana': (6, 12),
                      'mediodia': (11, 15), 'tarde': (12, 18),
                      'noche': (18, 24)}
    for i, t in enumerate(hourly.get('time') or []):
        dia = por_fecha.get(str(t)[:10])
        if not dia:
            continue
        try:
            hora = int(str(t)[11:13])
        except (ValueError, IndexError):
            continue
        for nombre, (h0, h1) in _bloques_horas.items():
            if not h0 <= hora < h1:
                continue
            bloque = dia.setdefault('bloques', {}).setdefault(
                nombre, {'temps': [], 'sens': [], 'codigos': [],
                         'nubes': []})
            for clave, campo in (('weather_code', 'codigos'),
                                 ('cloud_cover', 'nubes')):
                arr = hourly.get(clave) or []
                if i < len(arr) and _num(arr[i]) is not None:
                    bloque[campo].append(_num(arr[i]))
            for clave, campo in (('temperature_2m', 'temps'),
                                 ('apparent_temperature', 'sens')):
                arr = hourly.get(clave) or []
                if i < len(arr) and _num(arr[i]) is not None:
                    bloque[campo].append(_num(arr[i]))
    for dia in dias.values():
        for bloque in (dia.get('bloques') or {}).values():
            codigos = bloque.pop('codigos', [])
            bloque['codigo'] = (max(set(codigos), key=codigos.count)
                                if codigos else None)
            nubes = bloque.pop('nubes', [])
            bloque['nubosidad'] = (sum(nubes) / len(nubes)
                                   if nubes else None)
            for campo in ('temps', 'sens'):
                valores = bloque.pop(campo)
                bloque['media' if campo == 'temps'
                       else 'sens_media'] = (
                    sum(valores) / len(valores) if valores else None)
                if campo == 'temps' and valores:
                    bloque['min'] = min(valores)
                    bloque['max'] = max(valores)
    actual = datos.get('current') or {}
    if 0 in dias:
        for clave in ('temperature_2m', 'apparent_temperature'):
            if _num(actual.get(clave)) is not None:
                dias[0]['temps'].add(round(_num(actual[clave])))
    return _contexto(dias, fecha_hoy, corroboracion, fase_info,
                     eventos, fechas_permitidas, rels_default,
                     smn_intentado)


def contexto_desde_alertas(alertas, fechas_permitidas=None,
                           corroboracion=None, smn_intentado=False):
    """Contexto desde las alertas fuente (explicación de alertas)."""
    fuente = normalizar(" ".join(str(a or "") for a in (alertas or [])))
    fechas = list(fechas_permitidas or [])
    return {
        'dias': {}, 'dias_smn': {}, 'fecha_hoy': fechas[0] if fechas else None,
        'corroboracion': corroboracion,
        'smn_intentado': smn_intentado,
        'fase': None, 'residual_previo': False,
        'eventos': [], 'tipos_evento': set(),
        'fechas_permitidas': fechas,
        'rels_default': [],
        'fuente': fuente,
        'grados_fuente': {int(g) for g in _PATRON_GRADOS.findall(fuente)},
    }


def _contexto(dias, fecha_hoy, corroboracion, fase_info, eventos,
              fechas_permitidas, rels_default, smn_intentado):
    eventos = list(eventos or [])
    tipos = {e.get('tipo') for e in eventos if isinstance(e, dict)}
    for e in eventos:
        if not isinstance(e, dict):
            continue
        try:
            rel = (datetime.strptime(e.get('fecha'), "%Y-%m-%d")
                   - datetime.strptime(fecha_hoy, "%Y-%m-%d")).days
        except (ValueError, TypeError):
            continue
        if rel in dias:
            dias[rel].setdefault('eventos', set()).add(e.get('tipo'))
    if fechas_permitidas is None:
        fechas_permitidas = [dias[r]['fecha'] for r in sorted(dias)
                             if r >= 0 and dias[r]['fecha']]
    if rels_default is None:
        rels_default = [r for r in sorted(dias) if r >= 0]
    # Defensa en profundidad (web 23 dic 2026): si el SMN confirma
    # hoy el frente en la región con evento de norte y en Tempoal
    # ya hay viento fuerte hoy, la fase pública es en_curso aunque
    # quien calculó la fase no haya pasado la corroboración y la
    # caída fuerte de máxima sea mañana.
    fase = (fase_info or {}).get('fase')
    corr = corroboracion or {}
    fenomenos = corr.get('fenomenos') or {}
    hoy_dia = dias.get(0) or {}
    rafaga_hoy = hoy_dia.get('rafagas') or 0
    dir_hoy = hoy_dia.get('direccion')
    cuadrante_norte = dir_hoy is not None and (
        dir_hoy >= 315 or dir_hoy <= 90)
    viento_fuerte_hoy = bool(
        rafaga_hoy >= 45
        or (cuadrante_norte and rafaga_hoy >= 35))
    manana_dia = dias.get(1) or {}
    caida_manana = (
        (hoy_dia.get('tmax') or 0) - (manana_dia.get('tmax') or 0)
        if hoy_dia.get('tmax') is not None
        and manana_dia.get('tmax') is not None else 0)
    if (fase in ("futura", "sin_evidencia", None)
            and aviso_smn_leido(corr)
            and corr.get('frente_numero')
            and (corr.get('menciona_veracruz')
                 or corr.get('menciona_tamaulipas')
                 or corr.get('menciona_region'))
            and (fenomenos.get('norte') or corr.get('norte_rachas'))
            and viento_fuerte_hoy and caida_manana >= 3):
        fase = "en_curso"
    municipal = (corroboracion or {}).get('municipal') or {}
    dias_smn = {}
    for fecha, fila in municipal.items():
        try:
            rel = (datetime.strptime(fecha, "%Y-%m-%d")
                   - datetime.strptime(fecha_hoy, "%Y-%m-%d")).days
        except (ValueError, TypeError):
            continue
        dias_smn[rel] = fila
    return {
        'dias': dias, 'dias_smn': dias_smn, 'fecha_hoy': fecha_hoy,
        'corroboracion': corroboracion,
        'smn_intentado': smn_intentado,
        'fase': fase,
        'residual_previo': bool(
            (fase_info or {}).get('residual_previo')),
        'eventos': eventos, 'tipos_evento': tipos,
        'fechas_permitidas': list(fechas_permitidas),
        'rels_default': list(rels_default),
        'fuente': "", 'grados_fuente': set(),
    }


def _lluvia_importante(dia):
    if not dia:
        return False
    lluvia, prob, codigo = dia.get('lluvia'), dia.get('prob'), dia.get('codigo')
    if lluvia is not None and lluvia >= 5:
        return True
    if (lluvia or 0) >= 2 and (prob or 0) >= 50:
        return True
    return bool(codigo is not None and 61 <= codigo <= 99
                and (lluvia or 0) >= 1)


def _lluvia_alguna(dia):
    if not dia:
        return False
    if (dia.get('prob') or 0) >= 30 or (dia.get('lluvia') or 0) >= 1:
        return True
    codigo = dia.get('codigo')
    return bool(codigo is not None
                and (51 <= codigo <= 67 or 80 <= codigo <= 99))


def _lluvia_fuerte(dia):
    if not dia:
        return False
    if (dia.get('lluvia') or 0) >= 10:
        return True
    if (dia.get('lluvia') or 0) >= 5 and (dia.get('prob') or 0) >= 70:
        return True
    codigo = dia.get('codigo')
    return bool(codigo is not None and codigo in (65, 67, 82, 95, 96, 99))


def _norte_fuerte(dia, umbral=35):
    if not dia:
        return False
    if (dia.get('rafagas') or 0) >= 50:
        return True
    return bool(_es_norte(dia.get('direccion'))
                and (dia.get('rafagas') or 0) >= umbral)


def _temps_dia(dia):
    temps = set(dia.get('temps') or set())
    for clave in ('tmax', 'tmin', 'tmax_sens', 'tmin_sens'):
        if dia.get(clave) is not None:
            temps.add(round(dia[clave]))
    return temps


def _rel_de_fecha(ctx, fecha_iso):
    try:
        return (datetime.strptime(fecha_iso, "%Y-%m-%d")
                - datetime.strptime(ctx['fecha_hoy'], "%Y-%m-%d")).days
    except (ValueError, TypeError):
        return None


def _alcance_oracion(ctx, oracion):
    """Días (rel) de los que habla la oración; default del contexto."""
    rels = set()
    if re.search(r"\bantier\b", oracion):
        rels.add(-2)
    if re.search(r"\bayer\b", oracion):
        rels.add(-1)
    if re.search(r"pasado manana", oracion):
        rels.add(2)
    elif re.search(r"\bmanana\b(?!\s+(empieza|sera|habra|llovera|"
                   r"llega|viene|se|estara|amanece))", oracion) \
            and "por la manana" not in oracion \
            and "esta manana" not in oracion \
            and "de la manana" not in oracion:
        pass  # "mañana" suelto ambiguo: no acota solo
    if re.search(r"\bmanana\s+(empieza|sera|habra|hara|llovera|"
                 r"llega|viene|se|estara|amanece|amanecera|bajara|"
                 r"subira|refrescara|miercoles|jueves|viernes|"
                 r"sabado|domingo|lunes|martes)\b", oracion) \
            or re.search(r"(desde|para|hacia|hasta)\s+manana\b",
                         oracion) \
            or re.search(r"\bmanana\b[^.]{0,25}"
                         r"(por la tarde|por la noche|en la tarde|"
                         r"en la noche)", oracion) \
            or re.search(r"(tarde|noche) de manana\b", oracion):
        rels.add(1)
    if re.search(r"\bhoy\b|esta noche|esta tarde", oracion):
        rels.add(0)
    permitidas = {}
    for fecha in ctx['fechas_permitidas']:
        try:
            dt = datetime.strptime(fecha, "%Y-%m-%d")
        except (ValueError, TypeError):
            continue
        rel_wd = _rel_de_fecha(ctx, fecha)
        # Día de semana repetido en la ventana: manda el más
        # cercano a hoy, no el último de la lista.
        if dt.weekday() not in permitidas or (
                rel_wd is not None
                and abs(rel_wd) < abs(permitidas[dt.weekday()] or 99)):
            permitidas[dt.weekday()] = rel_wd
    for nombre, wd in _DIAS.items():
        if re.search(r"\b" + nombre + r"\b", oracion) and wd in permitidas:
            if permitidas[wd] is not None:
                rels.add(permitidas[wd])
    for coincidencia in _PATRON_FECHA.finditer(oracion):
        for fecha in ctx['fechas_permitidas']:
            try:
                dt = datetime.strptime(fecha, "%Y-%m-%d")
            except (ValueError, TypeError):
                continue
            if (dt.day == int(coincidencia.group(1))
                    and dt.month == _MESES[coincidencia.group(2)]):
                rel = _rel_de_fecha(ctx, fecha)
                if rel is not None:
                    rels.add(rel)
    return sorted(rels) if rels else list(ctx['rels_default'])


def _dias_alcance(ctx, rels):
    return [ctx['dias'][r] for r in rels if r in ctx['dias']]


def _evento_en(ctx, rels, tipos):
    if ctx['tipos_evento'] & set(tipos) and not ctx['dias']:
        return True
    return any((ctx['dias'].get(r, {}).get('eventos') or set())
               & set(tipos) for r in rels)


def _rel_bloque(ctx, clausula, oracion=""):
    """Día (rel) del bloque mañana/tarde/noche que nombra el texto.

    «Mañana por la tarde» y «la tarde del martes» son el bloque de
    mañana, no el de hoy (auditoría 28 dic 2026). La cláusula manda;
    si no nombra día, se mira la oración completa.
    """
    for texto in (clausula, oracion):
        if not texto:
            continue
        if texto is oracion and texto is not clausula:
            # Respaldo de oración solo con «mañana» al inicio o
            # «tarde/noche de mañana»: «desde mañana jueves, con
            # máxima de 31° por la tarde» es la tarde de HOY
            # (web 23 dic), no la del jueves.
            if re.match(r"\s*manana\b", texto) \
                    or re.search(r"(tarde|noche) de manana\b",
                                 texto):
                return 1
            continue
        if re.search(r"pasado manana", texto):
            return 2
        if re.search(r"\bantier\b", texto):
            return -2
        if re.search(r"\bayer\b", texto):
            return -1
        # Día de semana nombrado: el más cercano a hoy.
        candidatos = []
        for fecha in ctx.get('fechas_permitidas') or []:
            try:
                dt = datetime.strptime(fecha, "%Y-%m-%d")
            except (ValueError, TypeError):
                continue
            nombre = [n for n, wd in _DIAS.items()
                      if wd == dt.weekday()][0]
            if re.search(r"\b" + nombre + r"\b", texto):
                rel = _rel_de_fecha(ctx, fecha)
                if rel is not None:
                    candidatos.append(rel)
        if candidatos:
            return min(candidatos, key=abs)
        # «mañana» = día siguiente cuando acompaña a tarde/noche,
        # a un día de semana o a «por la mañana» («mañana por la
        # mañana»); «por la mañana» a secas es el bloque de hoy.
        if re.search(r"\bmanana\b[^.]{0,25}"
                     r"(por la tarde|por la noche|en la tarde|"
                     r"en la noche|por la manana)", texto) \
                or re.search(r"(tarde|noche|manana) de manana\b",
                             texto) \
                or re.search(r"\bmanana\s+(lunes|martes|miercoles|"
                             r"jueves|viernes|sabado|domingo)\b",
                             texto):
            return 1
        if re.search(r"\bhoy\b|esta noche|esta tarde|esta manana",
                     texto):
            return 0
    return 0


def verificar_texto(texto, ctx, publico=True, max_lineas=5,
                    max_caracteres=700):
    """
    Devuelve lista de motivos de rechazo (vacía = se puede publicar).

    Cada motivo es concreto y accionable para la autocorrección:
    qué se dijo y qué dicen los datos / el SMN.
    """
    motivos = []
    if not texto or not str(texto).strip():
        return ["el texto vino vacío"]
    texto = str(texto).strip()
    lineas = [l for l in texto.splitlines() if l.strip()]
    if not 1 <= len(lineas) <= max_lineas:
        motivos.append(f"tiene {len(lineas)} líneas y deben ser "
                       f"máximo {max_lineas}")
    if len(texto) > max_caracteres:
        motivos.append(f"tiene {len(texto)} caracteres y el máximo "
                       f"es {max_caracteres}")
    norm = normalizar(texto)
    if re.search(r"20\d\d", norm):
        motivos.append("menciona un año; no escribas años")
    if "record" in norm or "historic" in norm:
        motivos.append("habla de récord/histórico y eso no está en "
                       "los datos")
    # Basura de IA en cualquier superficie (28 dic 2026).
    motivos.extend(motivos_basura(texto))
    # Nombrar modelos/IA nunca va en texto de la IA, ni siquiera
    # en el ejecutivo: a la gente no le importa quién lo escribió.
    if re.search(r"\bgfs\b|\becmwf\b|open[- ]?meteo|"
                 r"inteligencia artificial|como (una )?ia\b|"
                 r"\bla ia\b|\bde la ia\b|"
                 r"\bensemble\b", norm):
        motivos.append("nombra modelos o inteligencia artificial; "
                       "descríbelo en palabras, sin decir quién o "
                       "qué modelo lo calculó")
    if publico and re.search(
            r"km/h|hpa|\bmb\b|\bmm\b|%|presion|sensacion termica|"
            r"https?://|www\.|gemini|groq|lectura de la ia|"
            # Tecnicismos en palabras y dominios sin esquema
            # (auditoría 28 dic 2026).
            r"kilometros? por hora|milimetros?|por ciento|"
            r"porcentajes?|hectopascales?|milibares?|"
            r"indice uv|radiacion ultravioleta|rayos uv|"
            r"\bmodelos?\b|"
            r"\b[a-z0-9-]+\.(com|mx|gob|org|net|io)\b", norm):
        motivos.append("mete tecnicismos, porcentajes, enlaces o "
                       "etiqueta de IA; al público va en palabras "
                       "simples, sin números técnicos")
    if not publico and re.search(r"https?://|www\.", norm):
        motivos.append("mete un enlace largo")
    # Ortografía/gramática básica (auditoría 23 dic 2026):
    # «¡At/ención» palabra partida con diagonal y «Harás caluroso»
    # (segunda persona) en renglón de bloque.
    if re.search(r"[a-zñáéíóú]/[a-zñáéíóú]", texto.lower()):
        motivos.append("trae una palabra partida con diagonal "
                       "(ej. «At/ención»); escríbela completa")
    if re.search(r"\bharas\b|\bharas\s+(caluroso|frio|fresco|"
                 r"calor|templado)", norm):
        motivos.append("dice «harás» (segunda persona) para el "
                       "clima; debe ser «hará» o «ambiente»")
    if publico and "probabilidad de lluvia" in norm:
        motivos.append("dice «probabilidad de lluvia», lenguaje "
                       "técnico; di en palabras si lloverá o no")

    # Contradicciones internas (avisos 26 y 27 dic 2026: el
    # párrafo IA decía chaqueta ligera/viento fuerte contra el
    # evento determinista chamarra gruesa y viento tranquilo;
    # cada parte pasaba sola, el conjunto no). Ropa gruesa y
    # ligera solo conviven con contraste de hora explícito
    # (temprano gruesa, conforme avance/tarde ligera).
    ropa_gruesa = re.search(
        r"(chamarra|chaqueta|abrigo|sueter) (gruesa|grueso|buena|"
        r"bueno|abrigadora)|abrigarse bien|bien abrigad", norm)
    ropa_ligera = re.search(
        r"(chamarra|chaqueta|abrigo|sueter) (ligera|ligero|"
        r"delgada|delgado)", norm)
    contraste_hora = re.search(
        r"conforme avance|al mediodia|por la tarde|en la tarde|"
        r"mas tarde|cuando suba|cuando caliente", norm)
    if ropa_gruesa and ropa_ligera and not contraste_hora:
        motivos.append(
            "se contradice en la ropa: pide chamarra gruesa y "
            "también chaqueta ligera sin aclarar la hora; deja una "
            "sola recomendación según el frío de los datos")
    viento_fuerte_txt = re.search(
        r"viento (muy )?(fuerte|soplara fuerte|sera fuerte)|"
        r"viento soplara (muy )?fuerte|norte (muy )?fuerte|"
        r"rafagas (muy )?fuertes|norteazo", norm)
    viento_calma_txt = re.search(
        r"viento (muy )?(tranquilo|calmo|leve|ligero)|sin viento|"
        r"viento en calma", norm)
    if viento_fuerte_txt and viento_calma_txt:
        motivos.append(
            "se contradice en el viento: dice viento fuerte y "
            "también viento tranquilo en el mismo texto; deja lo "
            "que digan los datos locales de Tempoal")

    corroboracion = ctx.get('corroboracion') or {}
    # PDF no leído (aviso_leido=False) no es aviso sin frente: no
    # se afirma corroboración ni se rechaza por «el aviso no lo
    # confirma» (auditoría 28 dic 2026).
    smn_ok = aviso_smn_leido(corroboracion)
    numero_smn = corroboracion.get('frente_numero')
    region_smn = bool(corroboracion.get('menciona_veracruz')
                      or corroboracion.get('menciona_tamaulipas')
                      or corroboracion.get('menciona_region'))
    fenomenos_smn = corroboracion.get('fenomenos') or {}
    fase = ctx.get('fase')
    residual = ctx.get('residual_previo') and fase == "futura"

    # --- Fechas y días de semana contra el calendario real ---
    ventana = {}
    for fecha in ctx['fechas_permitidas']:
        try:
            dt = datetime.strptime(fecha, "%Y-%m-%d")
            ventana[(dt.day, dt.month)] = dt
        except (ValueError, TypeError):
            continue
    for coincidencia in _PATRON_FECHA.finditer(norm):
        clave = (int(coincidencia.group(1)),
                 _MESES[coincidencia.group(2)])
        if ventana and clave not in ventana:
            motivos.append(
                f"menciona el {clave[0]} de {coincidencia.group(2)} "
                "y esa fecha no está en el periodo de los datos")
        # Día de semana junto a la fecha debe ser el real.
        antes = norm[max(0, coincidencia.start() - 20):
                     coincidencia.start()]
        for nombre, wd in _DIAS.items():
            if re.search(r"\b" + nombre + r"\b", antes) \
                    and clave in ventana \
                    and ventana[clave].weekday() != wd:
                motivos.append(
                    f"dice {nombre} {clave[0]} de "
                    f"{coincidencia.group(2)} pero ese día no cae "
                    f"{nombre}")
    dias_permitidos = {dt.weekday() for dt in ventana.values()}
    if ventana:
        for nombre, wd in _DIAS.items():
            if re.search(r"\b" + nombre + r"\b", norm) \
                    and wd not in dias_permitidos:
                motivos.append(
                    f"menciona el {nombre} y ese día no está en el "
                    "periodo permitido de los datos")

    # --- Frente: fase local + corroboración SMN/CONAGUA ---
    dice_frente = "frente" in norm
    if fase_contradice_texto(norm, fase, residual,
                             exigir_mencion=bool(numero_smn)):
        motivos.append(
            f"la fase del frente está mal dicha: los datos locales "
            f"dicen que el frente está en fase «{fase}» (antier, "
            "ayer, hoy, mañana y pasado revisados); reescribe sin "
            "decir que ya pasó si viene, ni que viene si ya pasó, "
            "y avísalo si viene o está entrando")
    for coincidencia in _PATRON_FRENTE_NUM.finditer(norm):
        numero_dicho = int(coincidencia.group(1))
        if f"frente frio numero {numero_dicho}" in ctx.get('fuente', ""):
            continue
        if not smn_ok or not numero_smn:
            motivos.append(
                f"cita el frente frío número {numero_dicho} pero el "
                "SMN/CONAGUA no lo confirmó (o no respondió); sin "
                "confirmación oficial no se pone número de frente")
        elif numero_dicho != int(numero_smn):
            motivos.append(
                f"dice frente frío número {numero_dicho} pero el "
                f"aviso vigente del SMN/CONAGUA dice número "
                f"{numero_smn}")
    for coincidencia in _PATRON_AVISO_NUM.finditer(norm):
        aviso_smn = corroboracion.get('numero_aviso')
        if not smn_ok or not aviso_smn \
                or coincidencia.group(1) != str(aviso_smn):
            motivos.append(
                f"cita el aviso {coincidencia.group(1)} y ese no es "
                "el aviso vigente del SMN/CONAGUA")
    if re.search(r"\bsmn\b|conagua", norm) and not corroboracion:
        motivos.append("cita al SMN/CONAGUA pero no hubo "
                       "corroboración oficial en esta corrida")
    elif not smn_ok and re.search(
            r"aviso (del|de|vigente|oficial)|frente[^.]{0,30}"
            r"confirmado por|confirmado por el smn", norm):
        motivos.append("afirma corroboración del aviso del SMN "
                       "pero el aviso no se pudo leer en esta "
                       "corrida; no lo cites")
    respaldo_frente_local = bool(
        fase in ("futura", "en_curso", "pasada")
        or _evento_en(ctx, list(ctx['dias']) or [0], ("frente_frio",))
        or "frente" in ctx.get('fuente', ""))
    if dice_frente and not numero_smn and not respaldo_frente_local:
        motivos.append(
            "afirma un frente frío que ni el SMN/CONAGUA ni los "
            "datos locales respaldan; describe solo el viento o el "
            "frío que sí dicen los datos, sin llamarlo frente")
    elif dice_frente and smn_ok and not numero_smn:
        motivos.append(
            "llama frente frío a algo que el aviso vigente del "
            "SMN/CONAGUA no confirma como frente; descríbelo en "
            "palabras (viento fuerte del norte, baja la "
            "temperatura) sin decir frente ni número")
    elif dice_frente and not smn_ok and ctx.get('smn_intentado') \
            and _PATRON_FRENTE_NUM.search(norm):
        pass  # ya cubierto arriba: sin SMN, sin número
    # Omisión: SMN confirma frente en la región y localmente viene
    # o entra, pero el texto no avisa viento/frío que preparar.
    if (numero_smn and region_smn
            and fase in ("futura", "en_curso") and dice_frente
            and not re.search(r"viento|norte|chamarra|aseguren|"
                              r"descenso|baja la temperatura|frio",
                              norm)):
        motivos.append(
            "el SMN/CONAGUA confirma el frente para "
            "Veracruz/Tamaulipas y los datos locales dicen que "
            f"viene/entra, pero el texto no avisa el viento del "
            "norte ni el descenso ni qué preparar")

    # --- Afirmaciones por oración contra los datos ---
    oraciones = [o for o in re.split(r"[.!?\n]+", norm) if o.strip()]
    for oracion in oraciones:
        rels = _alcance_oracion(ctx, oracion)
        dias = _dias_alcance(ctx, rels)
        dias_smn = [ctx['dias_smn'][r] for r in rels
                    if r in (ctx.get('dias_smn') or {})]
        fuente = ctx.get('fuente', "")

        # Lluvia negada vs lluvia importante en el alcance.
        if re.search(r"sin lluvia|no llovera|no va a llover|"
                     r"no se espera lluvia|no habra lluvia|"
                     r"dia seco|sin precipitaciones|"
                     r"no llovera nada", oracion):
            if any(_lluvia_importante(d)
                   or (d.get('prob') or 0) >= 50
                   or (d.get('lluvia') or 0) >= 2
                   or (d.get('codigo') is not None
                       and (61 <= d['codigo'] <= 67
                            or 80 <= d['codigo'] <= 99))
                   for d in dias) or \
                    any((m.get('prec') or 0) >= 5
                        or (m.get('probprec') or 0) >= 70
                        for m in dias_smn) or \
                    _evento_en(ctx, rels, ("lluvia_fuerte",
                                           "lluvia_importante",
                                           "tormenta")):
                motivos.append(
                    "dice que no lloverá pero los datos del periodo "
                    "que menciona traen lluvia importante; corrige "
                    "y avisa la lluvia")
        # Lluvia fuerte / tormenta / granizo sin respaldo.
        if re.search(r"lluvia (muy )?fuerte|lluvia intensa|"
                     r"mucha lluvia|llovera mucho|aguacero|"
                     r"chubascos fuertes", oracion):
            if dias and not any(_lluvia_fuerte(d) for d in dias) \
                    and not any((m.get('prec') or 0) >= 10
                                for m in dias_smn) \
                    and not _evento_en(ctx, rels, ("lluvia_fuerte",
                                                   "lluvia_importante",
                                                   "tormenta")) \
                    and "lluvia intensa" not in fuente \
                    and "lluvia fuerte" not in fuente:
                motivos.append(
                    "anuncia lluvia fuerte pero los datos del "
                    "periodo no traen lluvia de esa fuerza")
        if re.search(r"\btormenta", oracion) and not re.search(
                r"sin tormenta|no habra tormenta", oracion):
            codigos = [d.get('codigo') for d in dias]
            if dias and not any(c is not None and c >= 95
                                for c in codigos) \
                    and not _evento_en(ctx, rels, ("tormenta",)) \
                    and "tormenta" not in fuente:
                motivos.append(
                    "anuncia tormenta pero los datos no traen "
                    "tormenta en ese periodo")
        if "granizo" in oracion and not re.search(
                r"sin granizo|no habra granizo", oracion):
            codigos = [d.get('codigo') for d in dias]
            if dias and not any(c in (96, 99) for c in codigos) \
                    and not _evento_en(ctx, rels, ("granizo",)) \
                    and "granizo" not in fuente:
                motivos.append(
                    "anuncia granizo pero los datos no traen granizo")
        # Lluvia a secas sin respaldo alguno (no condicional).
        if re.search(r"\bllovera\b|va a llover|lluvia casi segura|"
                     r"se espera lluvia|habra lluvia", oracion) \
                and not re.search(r"puede|podria|si llueve|por si",
                                  oracion):
            if dias and not any(_lluvia_alguna(d) for d in dias) \
                    and "lluvia" not in fuente:
                motivos.append(
                    "asegura lluvia pero los datos del periodo no "
                    "traen lluvia")

        # Calma vs norte/viento fuerte; viento fuerte sin respaldo.
        if re.search(r"viento (muy )?(tranquilo|calmo|leve)|"
                     r"sin viento|no habra viento|sin norte|"
                     r"no habra norte", oracion):
            if any(_norte_fuerte(d) for d in dias) or \
                    any((m.get('rafagas') or 0) >= 40
                        and _es_norte(m.get('direccion'))
                        for m in dias_smn) or \
                    _evento_en(ctx, rels, ("norte", "viento_fuerte",
                                           "frente_frio")):
                motivos.append(
                    "dice viento tranquilo/sin norte pero los datos "
                    "traen viento fuerte del norte en ese periodo; "
                    "avísalo en palabras y qué asegurar")
        if re.search(r"viento muy fuerte|norte muy fuerte|"
                     r"rafagas muy fuertes|viento soplara muy "
                     r"fuerte", oracion):
            # Sin exención por fase ni por norte regional del SMN:
            # el norte de la costa no es viento fuerte en Tempoal
            # (avisos 26/27 dic: viento tranquilo local y el texto
            # anunció viento fuerte amparado en el SMN regional).
            if dias and not any(_norte_fuerte(d, 45) for d in dias) \
                    and not _evento_en(ctx, rels, ("norte",
                                                   "viento_fuerte")):
                motivos.append(
                    "anuncia viento muy fuerte pero los datos no "
                    "traen viento de esa fuerza en ese periodo")
        elif re.search(r"viento fuerte|norte fuerte|"
                       r"viento soplara fuerte|viento sera fuerte|"
                       r"rafagas fuertes|norteazo", oracion):
            if dias and not any(_norte_fuerte(d) for d in dias) \
                    and not _evento_en(ctx, rels, ("norte",
                                                   "viento_fuerte",
                                                   "frente_frio")) \
                    and not any((m.get('rafagas') or 0) >= 35
                                for m in dias_smn) \
                    and "viento fuerte" not in fuente \
                    and "norte fuerte" not in fuente:
                motivos.append(
                    "anuncia viento fuerte del norte pero los datos "
                    "no lo respaldan en ese periodo")

        # Temperaturas citadas deben existir en los datos (±1), y
        # con alcance temporal por cláusula: «31° por la tarde»
        # debe cuadrar con el bloque tarde que muestra la
        # tarjeta/web (media del bloque, 27° el 23 dic 2026), no
        # con la máxima horaria del mediodía ni con la máxima
        # diaria de otro modelo. Si las fuentes difieren >2°,
        # grado exacto solo el del bloque mostrado. Por cláusula
        # porque una oración puede traer tarde 27° y noche 21°.
        for clausula in re.split(r",|;|\by\b", oracion):
            grados = [int(g)
                      for g in _PATRON_GRADOS.findall(clausula)]
            for a, b in _PATRON_ENTRE.findall(clausula):
                grados += [int(a), int(b)]
            if not grados:
                continue
            bloque_nombre = None
            if re.search(r"por la tarde|esta tarde|en la tarde|"
                         r"\btarde\b", clausula):
                bloque_nombre = 'tarde'
            elif re.search(r"por la noche|esta noche|en la noche|"
                           r"\bnoche\b", clausula):
                bloque_nombre = 'noche'
            elif re.search(r"por la manana|esta manana|"
                           r"en la manana|de la manana", clausula):
                bloque_nombre = 'manana'
            elif re.search(r"\bmadrugada\b", clausula):
                bloque_nombre = 'madrugada'
            elif re.search(r"\bmediodia\b", clausula):
                bloque_nombre = 'mediodia'
            # Día del bloque: «mañana por la tarde», «tarde del
            # martes», ayer/antier/pasado mañana, o hoy.
            rel_bloque = (_rel_bloque(ctx, clausula, oracion)
                          if bloque_nombre else 0)
            bloque = ((ctx['dias'].get(rel_bloque) or {})
                      .get('bloques') or {}).get(bloque_nombre) \
                if bloque_nombre else None
            if bloque and bloque.get('media') is not None:
                media = bloque['media']
                sens = bloque.get('sens_media')
                for grado in grados:
                    if abs(grado - media) <= 2:
                        continue
                    if sens is not None and abs(grado - sens) <= 2 \
                            and re.search(r"se sentira|se siente|"
                                          r"sentira de", clausula):
                        continue
                    motivos.append(
                        f"cita {grado}° para el bloque "
                        f"{bloque_nombre} pero el grado que muestra "
                        f"la tarjeta/web en ese bloque es "
                        f"{round(media)}°; usa ese grado o no pongas "
                        "grado exacto de ese bloque (la máxima del "
                        "mediodía o de otro modelo no es el grado "
                        "de la tarde/noche)")
            else:
                permitidos = set()
                for d in dias:
                    permitidos |= _temps_dia(d)
                permitidos |= ctx.get('grados_fuente') or set()
                permitidos_smn = set()
                for m in dias_smn:
                    for clave in ('tmax', 'tmin'):
                        if m.get(clave) is not None:
                            permitidos_smn.add(round(m[clave]))
                if permitidos:
                    for grado in grados:
                        if not any(abs(grado - p) <= 1
                                   for p in permitidos) and not any(
                                abs(grado - p) <= 2
                                for p in permitidos_smn):
                            motivos.append(
                                f"cita {grado}° pero esa temperatura "
                                "no está en los datos del periodo "
                                "que menciona; usa solo los grados "
                                "de los datos")

        # Cielo despejado/nublado contra código y nubosidad
        # (28 dic 2026: «cielo completamente despejado» con
        # código 3 nublado; la compuerta no miraba el cielo).
        # Con bloque nombrado manda el bloque; si no, el día.
        dice_despejado = re.search(
            r"despejado|cielo limpio|cielo claro|soleado|"
            r"sin nubes|dia soleado", oracion) and not re.search(
            r"parcialmente|medio nublado|ratos de sol|"
            r"intervalos", oracion)
        dice_nublado = re.search(
            r"(totalmente|completamente|muy) nublado|"
            r"cielo nublado|dia nublado|amanecera nublado|"
            r"estara nublado|seguira nublado", oracion) \
            and not re.search(r"parcialmente|medio nublado",
                              oracion)
        if dice_despejado or dice_nublado:
            bloque_cielo = None
            for nombre_b, patron_b in (
                    ('manana', r"por la manana|esta manana|"
                     r"en la manana"),
                    ('tarde', r"por la tarde|esta tarde|"
                     r"en la tarde|\btarde\b"),
                    ('noche', r"por la noche|esta noche|"
                     r"en la noche|\bnoche\b")):
                if re.search(patron_b, oracion):
                    rel_cielo = _rel_bloque(ctx, oracion)
                    bloque_cielo = (
                        (ctx['dias'].get(rel_cielo) or {})
                        .get('bloques') or {}).get(nombre_b)
                    break
            if bloque_cielo and (bloque_cielo.get('codigo')
                                 is not None
                                 or bloque_cielo.get('nubosidad')
                                 is not None):
                codigo_c = bloque_cielo.get('codigo')
                nub_c = bloque_cielo.get('nubosidad')
                if dice_despejado and (codigo_c == 3
                                       or (nub_c or 0) >= 60):
                    motivos.append(
                        "dice despejado/soleado en un bloque que "
                        "los datos marcan nublado; di nublado o "
                        "nublado con ratos de sol según los datos")
                if dice_nublado and codigo_c in (0, 1) \
                        and (nub_c is None or nub_c <= 20):
                    motivos.append(
                        "dice nublado en un bloque que los datos "
                        "marcan despejado; corrige el cielo")
            elif dias:
                codigos_c = [d.get('codigo') for d in dias
                             if d.get('codigo') is not None]
                if dice_despejado and codigos_c and all(
                        c == 3 for c in codigos_c):
                    motivos.append(
                        "dice cielo despejado/soleado pero los "
                        "datos del periodo marcan nublado "
                        "(código de cielo cubierto); di nublado "
                        "o nublado con ratos de sol")
                if dice_nublado and codigos_c and all(
                        c in (0, 1) for c in codigos_c):
                    motivos.append(
                        "dice nublado pero los datos del periodo "
                        "marcan despejado; corrige el cielo")

        # Extremos y fenómenos especiales solo con respaldo.
        if re.search(r"\bhelada|helara|bajo cero", oracion):
            if dias and not any((d.get('tmin') or 99) <= 2
                                for d in dias) \
                    and "helada" not in fuente:
                motivos.append(
                    "anuncia helada pero las mínimas de los datos "
                    "no bajan a eso")
        if re.search(r"\bnieve|nevara|nevando", oracion) and not \
                re.search(r"no nieva|no nevara|sin nieve|"
                          r"no habra nieve|nieve es|error", oracion):
            codigos = [d.get('codigo') for d in dias]
            if dias and not any(c is not None and 71 <= c <= 86
                                for c in codigos) \
                    and not _evento_en(ctx, rels, ("nieve",)) \
                    and "nieve" not in fuente:
                motivos.append(
                    "anuncia nieve pero los datos no traen nieve "
                    "(en Tempoal eso sería error del modelo)")
        if re.search(r"inundacion|se inunda|rio crecido|"
                     r"desbord", oracion):
            if not _evento_en(ctx, rels, ("rio", "inundacion",
                                          "inundacion_pluvial")) \
                    and "inundacion" not in fuente \
                    and "rio" not in fuente:
                motivos.append(
                    "anuncia inundación/río crecido sin evento de "
                    "río o inundación que lo respalde")
        if re.search(r"calor extremo|ola de calor|mucho calor|"
                     r"golpe de calor", oracion):
            if dias and not any((d.get('tmax') or 0) >= 38
                                for d in dias) \
                    and not _evento_en(ctx, rels, ("calor_extremo",
                                                   "calor")) \
                    and "calor" not in fuente:
                motivos.append(
                    "anuncia calor extremo pero las máximas de los "
                    "datos no llegan a eso")
        if re.search(r"frio extremo|mucho frio|frio intenso|"
                     r"helado", oracion):
            if dias and not any((d.get('tmin') or 99) <= 10
                                or (d.get('tmax') or 99) <= 18
                                for d in dias) \
                    and not _evento_en(ctx, rels, ("frio",
                                                   "frente_frio")) \
                    and "frio" not in fuente:
                motivos.append(
                    "anuncia frío extremo pero los datos no traen "
                    "ese frío en ese periodo")
        if re.search(r"\bniebla\b", oracion) and not re.search(
                r"sin niebla|no habra niebla", oracion):
            codigos = [d.get('codigo') for d in dias]
            if dias and not any(c in (45, 48) for c in codigos) \
                    and not _evento_en(ctx, rels, ("niebla",)) \
                    and "niebla" not in fuente:
                motivos.append(
                    "anuncia niebla pero los datos no traen niebla")

        # Negaciones falsas básicas (auditoría 28 dic 2026):
        # sin niebla/tormenta/frío/calor contra los datos.
        if re.search(r"sin niebla|no habra niebla|"
                     r"no amanecera con niebla", oracion):
            if any(d.get('codigo') in (45, 48) for d in dias) \
                    or _evento_en(ctx, rels, ("niebla",)):
                motivos.append(
                    "dice sin niebla pero los datos traen niebla "
                    "en ese periodo; avísala y pide cuidado en "
                    "carretera")
        if re.search(r"sin tormenta|no habra tormenta|"
                     r"no se espera tormenta", oracion):
            if any((d.get('codigo') or 0) >= 95 for d in dias) \
                    or _evento_en(ctx, rels, ("tormenta",)):
                motivos.append(
                    "dice sin tormenta pero los datos traen "
                    "tormenta en ese periodo; avísala")
        if re.search(r"no hara frio|sin frio|nada de frio",
                     oracion):
            if dias and any((d.get('tmin') or 99) <= 12
                            or (d.get('tmax') or 99) <= 18
                            for d in dias):
                motivos.append(
                    "dice que no hará frío pero los datos traen "
                    "frío en ese periodo; avisa la chamarra")
        if re.search(r"no hara calor|sin calor|nada de calor",
                     oracion):
            if dias and any((d.get('tmax') or 0) >= 35
                            for d in dias):
                motivos.append(
                    "dice que no hará calor pero los datos traen "
                    "calor fuerte en ese periodo")

        # Ropa extrema contra la temperatura del alcance: chamarra
        # gruesa con mínimas cálidas, manga corta con máximas
        # frías (auditoría 28 dic 2026; avisos 26/27 dic).
        if dias:
            tmins = [d['tmin'] for d in dias
                     if d.get('tmin') is not None]
            tmaxs = [d['tmax'] for d in dias
                     if d.get('tmax') is not None]
            if tmins and min(tmins) >= 19 and re.search(
                    r"(chamarra|chaqueta|abrigo|sueter) "
                    r"(gruesa|grueso|buena|bueno|abrigadora)|"
                    r"abrigarse bien|bien abrigad|"
                    r"gorro y guantes|bufanda", oracion):
                motivos.append(
                    "pide chamarra gruesa/abrigo pero ni la "
                    "mínima del periodo baja a frío; la ropa va "
                    "según la temperatura de los datos")
            if tmaxs and max(tmaxs) <= 19 and re.search(
                    r"manga corta|shorts|bermuda|"
                    r"(chamarra|chaqueta) (ligera|ligero)|"
                    r"sin chamarra|ropa ligera", oracion):
                motivos.append(
                    "pide manga corta/ropa ligera pero ni la "
                    "máxima del periodo sube a templado; la ropa "
                    "va según la temperatura de los datos")

        # UV/sol que quema sin respaldo (auditoría 28 dic 2026).
        if re.search(r"uv (extremo|muy alto)|"
                     r"sol quemara|quema mucho la piel|"
                     r"quemara la piel|protector solar obligatorio|"
                     r"radiacion (extrema|muy alta)", oracion):
            uvs = [d['uv'] for d in dias if d.get('uv') is not None]
            umbral = 10 if "extremo" in oracion \
                or "extrema" in oracion else 6
            if uvs and max(uvs) < umbral:
                motivos.append(
                    "anuncia sol/UV extremo que quema pero el "
                    "índice de los datos no llega a eso en ese "
                    "periodo")

    # Omisión SMN: fenómeno confirmado en la región con respaldo
    # local importante y el texto ni lo menciona.
    hoy_manana = [ctx['dias'][r] for r in (0, 1) if r in ctx['dias']]
    if smn_ok and region_smn and fenomenos_smn.get('lluvia') \
            and any(_lluvia_importante(d) for d in hoy_manana) \
            and not re.search(r"lluvia|llovera|paraguas|chubasco",
                              norm):
        motivos.append(
            "el SMN/CONAGUA confirma lluvia para Veracruz/"
            "Tamaulipas y los datos locales traen lluvia importante, "
            "pero el texto no la menciona")
    if smn_ok and region_smn and fenomenos_smn.get('norte') \
            and any(_norte_fuerte(d) for d in hoy_manana) \
            and not re.search(r"viento|norte|aseguren", norm):
        motivos.append(
            "el SMN/CONAGUA confirma evento de norte para la región "
            "y los datos locales traen viento fuerte del norte, "
            "pero el texto no lo avisa")

    # Sin duplicados, en orden.
    vistos, unicos = set(), []
    for motivo in motivos:
        if motivo not in vistos:
            vistos.add(motivo)
            unicos.append(motivo)
    return unicos


def prompt_correccion(prompt_original, texto_rechazado, motivos):
    """Prompt de autocorrección: motivo concreto y reescribir."""
    lista = "\n".join(f"- {m}" for m in motivos)
    return (
        prompt_original
        + "\n\nTu texto anterior NO pasó la comprobación contra los "
        "datos locales y el aviso oficial del SMN/CONAGUA, así que "
        "no se publicó. Texto rechazado:\n«"
        + str(texto_rechazado).strip()
        + "»\nMotivos concretos:\n" + lista
        + "\nReescribe el texto completo corrigiendo SOLO eso, con "
        "los mismos datos de arriba. No inventes nada nuevo.")
