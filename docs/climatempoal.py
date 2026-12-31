#!/usr/bin/env python3
# ClimaTempoal en terminal — mismos datos que la web
# https://nanarro.github.io/ClimaTempoal/
#
# Interfaz gráfica de terminal (TUI) de pantalla completa, puerto de
# la versión en Rust aprobada por Genaro: cajas que se redibujan según
# el zoom/ancho real, temperatura en dígitos grandes, gráfica de
# próximas horas con barras etiquetadas de temperatura y lluvia.
# Solo biblioteca estándar y ANSI puro (sin curses): corre en Termux,
# Linux, macOS, Windows (Terminal/PowerShell) y a-Shell en iOS/iPadOS.
# Sin terminal interactiva, o con --simple, imprime texto simple.
import json, math, os, re, shutil, sys, textwrap, time, unicodedata
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

VERSION = "2.0.0"
BASE = "https://nanarro.github.io/ClimaTempoal/data"
API = ("https://api.open-meteo.com/v1/forecast?latitude=21.5189&longitude=-98.3867"
       "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,wind_direction_10m,wind_gusts_10m,pressure_msl"
       "&hourly=temperature_2m,precipitation_probability,weather_code"
       "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset,uv_index_max"
       "&timezone=America%2FMexico_City&forecast_days=7")
# El mismo ensemble ECMWF que usa la web para la lluvia por bloques:
# sin esto la terminal diría un % distinto al de la página.
ENSEMBLE = ("https://ensemble-api.open-meteo.com/v1/ensemble?latitude=21.5189"
            "&longitude=-98.3867&timezone=America%2FMexico_City&forecast_days=1"
            "&models=ecmwf_ifs025_ensemble&hourly=temperature_2m,precipitation")

# ── colores ──────────────────────────────────────────────
# Un "span" es (texto, código ANSI o None). Las líneas de la TUI son
# listas de spans; así el ancho visible se calcula sin contar códigos.
USAR_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ
def c(code, s): return f"\033[{code}m{s}\033[0m" if USAR_COLOR else s
AZUL=lambda s:c("1;34",s); CIAN=lambda s:c("1;36",s); ROJO=lambda s:c("1;31",s)
AMAR=lambda s:c("1;33",s); VERDE=lambda s:c("1;32",s); GRIS=lambda s:c("2;37",s)
BLANCO=lambda s:c("1;37",s); MAG=lambda s:c("1;35",s)
BARRA_AZUL=lambda s:c("34",s); BARRA_CIAN=lambda s:c("36",s)
BARRA_AMAR=lambda s:c("33",s); BARRA_ROJO=lambda s:c("31",s)

# Códigos para spans de la TUI.
C_AZUL, C_CIAN, C_ROJO = "1;34", "1;36", "1;31"
C_AMAR, C_VERDE, C_GRIS = "1;33", "1;32", "2;37"
C_BLANCO, C_MAG = "1;37", "1;35"
# Barras sin negrita: el cian en negrita se veía blanco en Termux.
B_AZUL, B_CIAN, B_AMAR, B_ROJO = "34", "36", "33", "31"

ICONOS = {0:("☀","Despejado"),1:("☀","Mayormente despejado"),2:("☁","Parcialmente nublado"),
3:("☁","Nublado"),45:("≡","Niebla"),48:("≡","Niebla"),51:("☂","Llovizna ligera"),
53:("☂","Llovizna"),55:("☂","Llovizna fuerte"),61:("☂","Lluvia ligera"),
63:("☂","Lluvia"),65:("☂","Lluvia fuerte"),66:("☂","Lluvia helada"),67:("☂","Lluvia helada"),
71:("❄","Nieve ligera"),73:("❄","Nieve"),75:("❄","Nieve fuerte"),77:("❄","Granos de nieve"),
80:("☂","Chubascos ligeros"),81:("☂","Chubascos"),82:("⚡","Chubascos fuertes"),
85:("❄","Chubascos de nieve"),86:("❄","Chubascos de nieve"),95:("⚡","Tormenta"),
96:("⚡","Tormenta con granizo"),99:("⚡","Tormenta con granizo")}
def icono(code): return ICONOS.get(code, ("●","—"))
DIRS = ["N","NE","E","SE","S","SO","O","NO"]
def direccion(grados):
    if grados is None: return "—"
    return DIRS[round(grados/45) % 8]
DIAS = ["lun","mar","mié","jue","vie","sáb","dom"]

ANSI = re.compile(r"\033\[[0-9;]*m")
def visible(s): return len(ANSI.sub("", s))

def ancho_char(ch):
    """Ancho en celdas: acentos e iconos simples = 1, CJK = 2,
    marcas combinantes = 0. Sin emoji anchos que descuadren."""
    if unicodedata.combining(ch): return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1

def ancho_texto(s):
    return sum(ancho_char(ch) for ch in s)

def ancho_spans(spans):
    return sum(ancho_texto(t) for t, _ in spans)

def recortar(s, w):
    """Recorta texto plano a w celdas, con … si no cabe."""
    if ancho_texto(s) <= w: return s
    if w <= 0: return ""
    out, usado = "", 0
    for ch in s:
        a = ancho_char(ch)
        if usado + a > w - 1: break
        out += ch; usado += a
    return out + "…"

def bajar(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "ClimaTempoal-Terminal", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))

def bajar_seguro(url):
    try: return bajar(url)
    except Exception: return None

def ancho():
    # Modo simple: adaptable al zoom, sin ancho fijo.
    try: cols = shutil.get_terminal_size().columns
    except OSError: cols = 44
    return max(24, min(cols, 88))

def num(v, sufijo=""):
    return "—" if v is None else f"{v:.0f}{sufijo}"

def bloque(horas, temps, probs, codes, h0, h1):
    idx = [i for i, h in enumerate(horas) if h0 <= int(h[11:13]) < h1]
    if not idx: return None
    t = [temps[i] for i in idx if temps[i] is not None]
    p = [probs[i] for i in idx if probs[i] is not None]
    cod = Counter(codes[i] for i in idx).most_common(1)[0][0]
    return (sum(t)/len(t) if t else None,
            max(p) if p else None, cod)

def ensemble_bloque(ens, hoy, h0, h1):
    """Igual que la web: un miembro dice que llueve si acumula
    más de 0.1 mm en el bloque. Devuelve (% lluvia, dispersión)."""
    if not ens: return None
    hourly = ens.get("hourly") or {}
    times = hourly.get("time") or []
    idx = [i for i, t in enumerate(times)
           if t[:10] == hoy and h0 <= int(t[11:13]) < h1]
    if not idx: return None
    medias, con_lluvia, miembros = [], 0, 0
    for clave in sorted(k for k in hourly
                        if k.startswith("temperature_2m_member")):
        sufijo = clave[len("temperature_2m"):]
        temps = [hourly[clave][i] for i in idx
                 if hourly[clave][i] is not None]
        prec = [hourly.get("precipitation" + sufijo, [None]*len(times))[i]
                for i in idx]
        prec = [v for v in prec if v is not None]
        if not temps or not prec: continue
        medias.append(sum(temps)/len(temps))
        if sum(prec) > 0.1: con_lluvia += 1
        miembros += 1
    if not miembros: return None
    media = sum(medias)/len(medias)
    dispersion = math.sqrt(sum((m-media)**2 for m in medias)/len(medias))
    return round(100*con_lluvia/miembros), round(dispersion, 1)

def confianza(resumenes):
    """La misma regla de la web: dispersión + acuerdo de lluvia."""
    if not resumenes or any(r is None for r in resumenes): return None
    dispersion_media = sum(r[1] for r in resumenes)/len(resumenes)
    acuerdo = min(max(r[0], 100-r[0]) for r in resumenes)
    if dispersion_media <= 1.5 and acuerdo >= 80: return "ALTA"
    if dispersion_media >= 3.0 or acuerdo < 60: return "BAJA"
    return "MEDIA"

def vigente(marca, horas=6):
    """La web esconde interpretación y avisos de más de 6 horas."""
    if not marca: return False
    try:
        t = datetime.fromisoformat(marca.replace("Z", "+00:00"))
        if t.tzinfo is None: t = t.replace(tzinfo=timezone.utc)
        edad = (datetime.now(timezone.utc) - t).total_seconds()
        return -900 <= edad < horas*3600
    except ValueError:
        return False

# ── datos ya procesados, listos para dibujar ─────────────
def cargar():
    """Descarga todo en paralelo y procesa. Devuelve (datos, crudo).
    Lanza excepción si Open-Meteo no responde."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_clima = pool.submit(bajar, API)
        f_ens = pool.submit(bajar_seguro, ENSEMBLE)
        f_interp = pool.submit(bajar_seguro, f"{BASE}/interpretacion.json")
        f_alerta = pool.submit(bajar_seguro, f"{BASE}/alerta-actual.json")
        clima = f_clima.result()
        ens, interp, alerta = f_ens.result(), f_interp.result(), f_alerta.result()

    cur, dia, hora = clima["current"], clima["daily"], clima["hourly"]
    ic, desc = icono(cur["weather_code"])
    hoy = dia["time"][0]
    dato_hora = (cur.get("time") or "")[11:16]

    alerta_lineas = None
    if alerta and alerta.get("eventos") and vigente(alerta.get("actualizada")):
        alerta_lineas = []
        for e in alerta["eventos"]:
            alerta_lineas.append(f"{e.get('titulo','Aviso')}: {e.get('detalle','')}")
            if e.get("preparar"):
                alerta_lineas.append(f"Prepárense: {e['preparar']}")

    idx_hoy = [i for i, h in enumerate(hora["time"]) if h.startswith(hoy)]
    horas = [hora["time"][i] for i in idx_hoy]
    temps = [hora["temperature_2m"][i] for i in idx_hoy]
    probs = [hora["precipitation_probability"][i] for i in idx_hoy]
    codes = [hora["weather_code"][i] for i in idx_hoy]
    definiciones = [("Por la mañana", 6, 12, "☀"),
                    ("Por la tarde", 12, 18, "☀"),
                    ("Por la noche", 18, 24, "☾")]
    resumenes_ens = [ensemble_bloque(ens, hoy, h0, h1)
                     for _, h0, h1, _ in definiciones]
    conf = confianza(resumenes_ens)

    # Segmentos cortos de "ahora": se empaquetan según el ancho.
    segmentos = [
        [("Sensación ", C_GRIS), (num(cur["apparent_temperature"], "°"), None)],
        [("Humedad ", C_GRIS), (num(cur["relative_humidity_2m"], "%"), None)],
        [("Viento ", C_GRIS),
         (f"{direccion(cur['wind_direction_10m'])} "
          f"{num(cur['wind_speed_10m'])} km/h", None)],
        [("Ráfagas ", C_GRIS), (num(cur["wind_gusts_10m"]), None)],
        [("Hoy ", C_GRIS),
         (num(dia["temperature_2m_min"][0], "°"), C_AZUL),
         (" / ", None),
         (num(dia["temperature_2m_max"][0], "°"), C_ROJO)],
        [("Lluvia ", C_GRIS),
         (num(dia["precipitation_probability_max"][0], "%"), C_CIAN)],
        [("UV ", C_GRIS), (num(dia["uv_index_max"][0]), C_AMAR)],
        [("☀ ", C_AMAR), ((dia["sunrise"][0] or "")[11:16], None)],
        [("☾ ", C_MAG), ((dia["sunset"][0] or "")[11:16], None)],
    ]
    if conf:
        segmentos.append([("Confianza ", C_GRIS), (conf, None)])
    if dato_hora:
        segmentos.append([("Dato de las ", C_GRIS), (dato_hora, None)])

    interpretacion = None
    if interp and interp.get("text") and vigente(interp.get("generated_at")):
        interpretacion = interp["text"].strip()

    bloques = []
    for (nombre, h0, h1, em), res_ens in zip(definiciones, resumenes_ens):
        b = bloque(horas, temps, probs, codes, h0, h1)
        if not b: continue
        t, p_det, cod = b
        # Lluvia del ensemble, como la web; determinista solo de respaldo.
        p = res_ens[0] if res_ens else p_det
        i2, d2 = icono(cod)
        bloques.append(f"{em} {nombre}: {i2} {num(t, '°')} · {d2} · lluvia {num(p, '%')}")

    # Próximas 12 horas desde la hora del dato (hora de Tempoal,
    # no la del teléfono si anda en otro lugar).
    ahora_h = int((cur.get("time") or hoy + "T00:00")[11:13])
    proximas = [(hora["time"][i][11:16], hora["temperature_2m"][i],
                 hora["precipitation_probability"][i])
                for i in range(len(hora["time"]))
                if hora["time"][i] >= hoy + f"T{ahora_h:02d}:00"][:12]
    proximas = [p for p in proximas if p[1] is not None]

    dias = []
    for i in range(min(7, len(dia["time"]))):
        f = datetime.fromisoformat(dia["time"][i])
        nombre = "Hoy" if i == 0 else DIAS[f.weekday()] + f" {f.day}"
        i2, d2 = icono(dia["weather_code"][i])
        dias.append((nombre, i2,
                     num(dia["temperature_2m_min"][i], "°"),
                     num(dia["temperature_2m_max"][i], "°"),
                     num(dia["precipitation_probability_max"][i], "%"), d2))

    datos = {
        "icono": ic, "descripcion": desc,
        "temperatura": num(cur["temperature_2m"], "°"),
        "temperatura_valor": cur["temperature_2m"],
        "segmentos": segmentos, "alerta": alerta_lineas,
        "interpretacion": interpretacion, "bloques": bloques,
        "proximas": proximas, "dias": dias,
    }
    crudo = {"clima": clima, "conf": conf, "bloques": bloques,
             "proximas": proximas, "dias": dias,
             "alerta": alerta_lineas, "interpretacion": interpretacion,
             "segmentos": segmentos}
    return datos, crudo

# ── salida simple (sin tty o con --simple) ───────────────
def caja_simple(titulo, lineas, color=AZUL):
    # Sin borde derecho: estilo fastfetch, solo barra izquierda.
    w = ancho() - 4
    print(color("╭─ ") + color(titulo))
    for ln in lineas:
        if "\033" in ln or "━" in ln:
            print(color("│ ") + ln); continue
        for parte in textwrap.wrap(ln, w, break_long_words=False,
                                   break_on_hyphens=False) or [""]:
            print(color("│ ") + parte)
    print(color("╰─"))

def spans_a_texto(spans):
    return "".join(c(cod, t) if cod else t for t, cod in spans)

def empaquetar_simple(segmentos, sangria="  "):
    limite = ancho() - 2
    linea, largo = "", 0
    for seg in segmentos:
        seg_txt, seg_largo = spans_a_texto(seg), ancho_spans(seg)
        if largo and largo + 2 + seg_largo > limite:
            print(sangria + linea); linea, largo = "", 0
        if largo:
            linea += "  "; largo += 2
        linea += seg_txt; largo += seg_largo
    if linea: print(sangria + linea)

def imprimir_simple(datos):
    ic, desc = datos["icono"], datos["descripcion"]
    print()
    if ancho() >= 34:
        print(AZUL("  ╭─ ") + BLANCO(f"{ic} ClimaTempoal") + GRIS(" · AL MOMENTO"))
        print(AZUL("  │  ") + GRIS("Protección Civil de Tempoal"))
    else:  # zoom muy grande: el encabezado también se apila
        print(AZUL("  ╭─ ") + BLANCO(f"{ic} ClimaTempoal"))
        print(AZUL("  │  ") + GRIS("AL MOMENTO"))
        print(AZUL("  │  ") + GRIS("Protección Civil"))
        print(AZUL("  │  ") + GRIS("de Tempoal"))
    print(AZUL("  ╰─"))
    print()

    if datos["alerta"]:
        caja_simple("AVISO PARA TEMPOAL", datos["alerta"], ROJO); print()

    empaquetar_simple([[(f"{ic}  ", None),
                        (datos["temperatura"], C_BLANCO),
                        (f"  {desc}", None)]])
    empaquetar_simple(datos["segmentos"])
    print()

    if datos["interpretacion"]:
        caja_simple("Cómo viene el día", [datos["interpretacion"]], CIAN); print()

    if datos["bloques"]:
        lineas = []
        for una in datos["bloques"]:
            if len(una) <= ancho() - 4:
                lineas.append(una)
            else:
                corte = una.rfind(" · ", 0, ancho() - 4)
                if corte > 0:
                    lineas.append(una[:corte])
                    lineas.append("   " + una[corte + 3:])
                else:
                    lineas.append(una)
        caja_simple("Hoy por bloques", lineas, VERDE); print()

    prox = datos["proximas"]
    if prox:
        tmin = min(p[1] for p in prox); tmax = max(p[1] for p in prox)
        lineas = []
        for hh, t, p in prox:
            sufijo = f" {t:.0f}° {num(p, '%')}"
            espacio = ancho() - 2 - 6 - len(sufijo) - 1
            fraccion = (t - tmin) / max(4.0, tmax - tmin)
            n = 3 + round(fraccion * max(0, espacio - 3))
            color = (BARRA_AZUL if t < 16 else BARRA_CIAN if t < 24
                     else BARRA_AMAR if t < 32 else BARRA_ROJO)
            lineas.append(f"{hh} {color('━' * n)}{sufijo}")
        caja_simple("Próximas horas", lineas, MAG); print()

    lineas = []
    for nombre, i2, mn, mx, prob, d2 in datos["dias"]:
        temperaturas = f"{AZUL(mn)}/{ROJO(mx)}"
        base = f"{nombre:<8} {i2} {mn}/{mx} {prob} {d2}"
        if len(base) <= ancho() - 4:
            lineas.append(f"{nombre:<8} {i2} {temperaturas} {prob} {d2}")
        else:
            lineas.append(f"{nombre:<8} {i2} {temperaturas} {prob}")
            lineas.append(f"         {d2}")
    caja_simple("Próximos 7 días", lineas, AZUL)
    print()
    for parte in textwrap.wrap(
            "Mismos datos que la web · Página gestionada por "
            "Genaro Mateos Castro", ancho() - 2):
        print(GRIS("  " + parte))
    print()
    return 0

# ── TUI de pantalla completa (ANSI puro) ─────────────────
# Dígitos grandes con bloques █, 5 filas de alto y 4 de ancho,
# los mismos glifos de la versión Rust.
GLIFOS = {
    "0": [" ██ ", "█  █", "█  █", "█  █", " ██ "],
    "1": ["  █ ", " ██ ", "  █ ", "  █ ", " ███"],
    "2": [" ██ ", "█  █", "  █ ", " █  ", "████"],
    "3": ["███ ", "   █", " ██ ", "   █", "███ "],
    "4": ["   █", "  ██", " █ █", "████", "   █"],
    "5": ["████", "█   ", "███ ", "   █", "███ "],
    "6": [" ██ ", "█   ", "███ ", "█  █", " ██ "],
    "7": ["████", "   █", "  █ ", " █  ", " █  "],
    "8": [" ██ ", "█  █", " ██ ", "█  █", " ██ "],
    "9": [" ██ ", "█  █", " ███", "   █", " ██ "],
    "-": ["    ", "    ", "████", "    ", "    "],
    "°": ["██", "██", "  ", "  ", "  "],
}

def temperatura_grande(valor):
    if valor is None: return None
    texto = f"{valor:.0f}°"
    filas = [""] * 5
    for i, ch in enumerate(texto):
        g = GLIFOS.get(ch, ["    "] * 5)
        for f in range(5):
            filas[f] += (" " if i else "") + g[f]
    return filas

def color_temperatura(t):
    if t < 16: return B_AZUL
    if t < 24: return B_CIAN
    if t < 32: return B_AMAR
    return B_ROJO

def envolver(spans, w):
    """Envuelve una línea de spans a w celdas, por palabras,
    sin partirlas salvo que una palabra sola no quepa."""
    if w <= 0: return [spans]
    # Tokeniza en palabras conservando su estilo.
    palabras = []  # (texto, código, es_espacio_previo)
    for texto, cod in spans:
        for parte in re.split(r"(\s+)", texto):
            if not parte: continue
            if parte.isspace():
                if palabras: palabras[-1] = (palabras[-1][0], palabras[-1][1], True)
            else:
                palabras.append((parte, cod, False))
    if not palabras: return [[("", None)]]
    lineas, actual, largo = [], [], 0
    for texto, cod, espacio_despues in palabras:
        # Palabra más ancha que la caja: se parte en trozos.
        while ancho_texto(texto) > w:
            if actual:
                lineas.append(actual); actual, largo = [], 0
            trozo, usado = "", 0
            for ch in texto:
                if usado + ancho_char(ch) > w: break
                trozo += ch; usado += ancho_char(ch)
            lineas.append([(trozo, cod)])
            texto = texto[len(trozo):]
        a = ancho_texto(texto)
        if largo and largo + 1 + a > w:
            lineas.append(actual); actual, largo = [], 0
        if largo:
            actual.append((" ", None)); largo += 1
        actual.append((texto, cod)); largo += a
    if actual: lineas.append(actual)
    return lineas or [[("", None)]]

def empaquetar(segmentos, w):
    """Junta segmentos cortos en líneas que caben en la caja."""
    lineas, actual, largo = [], [], 0
    for seg in segmentos:
        seg_largo = ancho_spans(seg)
        if largo and largo + 2 + seg_largo > w:
            lineas.append(actual); actual, largo = [], 0
        if largo:
            actual.append(("  ", None)); largo += 2
        actual.extend(seg); largo += seg_largo
    if actual: lineas.append(actual)
    # Un segmento solo más ancho que la caja se envuelve.
    salida = []
    for ln in lineas:
        salida.extend(envolver(ln, w) if ancho_spans(ln) > w else [ln])
    return salida

def caja(titulo, color, lineas, ancho_caja):
    """Caja con bordes completos. lineas: listas de spans ya
    envueltas al interior útil (ancho_caja - 4, con un espacio
    de aire a cada lado). Devuelve líneas de spans de ancho
    exacto ancho_caja."""
    interior = max(1, ancho_caja - 4)
    borde = lambda s: (s, color)
    titulo = f" {titulo} " if titulo.strip() else ""
    titulo = recortar(titulo, max(0, ancho_caja - 4))
    relleno = ancho_caja - 2 - ancho_texto(titulo)
    salida = [[borde("╭─"), (titulo, color), borde("─" * max(0, relleno - 1) + "╮")]]
    for ln in lineas:
        falta = interior - ancho_spans(ln)
        salida.append([borde("│ "), *ln, (" " * max(0, falta), None), borde(" │")])
    salida.append([borde("╰" + "─" * (ancho_caja - 2) + "╯")])
    return salida

def seccion_ahora(datos, ancho_caja):
    interior = max(1, ancho_caja - 4)
    lineas = []
    grande = temperatura_grande(datos["temperatura_valor"])
    ancho_grande = ancho_texto(grande[0]) if grande else 0
    if grande and ancho_grande <= interior:
        cod = "1;" + color_temperatura(datos["temperatura_valor"] or 20)
        palabra_larga = max((len(p) for p in datos["descripcion"].split()),
                            default=0)
        al_lado = ancho_grande + 3 + max(palabra_larga, 2) <= interior
        palabras = datos["descripcion"].split()
        for i, fila in enumerate(grande):
            spans = [(fila, cod)]
            if al_lado:
                if i == 0:
                    spans.append((f"   {datos['icono']}", None))
                elif i - 1 < len(palabras):
                    spans.append((f"   {palabras[i - 1]}", C_BLANCO))
            lineas.append(spans)
        if not al_lado:
            lineas.extend(envolver(
                [(f"{datos['icono']}  ", None),
                 (datos["descripcion"], C_BLANCO)], interior))
        elif len(palabras) > 4:  # descripción larga: resto debajo
            lineas.extend(envolver(
                [(" ".join(palabras[4:]), C_BLANCO)], interior))
    else:
        lineas.extend(envolver(
            [(f"{datos['icono']}  ", None),
             (datos["temperatura"], C_BLANCO),
             (f"  {datos['descripcion']}", None)], interior))
    lineas.extend(empaquetar(datos["segmentos"], interior))
    return caja("Ahora", C_AZUL, lineas, ancho_caja)

def seccion_proximas(datos, ancho_caja):
    interior = max(1, ancho_caja - 4)
    prox = datos["proximas"]
    tmin = min(p[1] for p in prox); tmax = max(p[1] for p in prox)
    # Leyenda: que se entienda sin adivinar.
    lineas = envolver([("Barra de color: temperatura · ", C_GRIS),
                       ("barra azul: probabilidad de lluvia", B_AZUL)],
                      interior)
    for hh, t, p in prox:
        fraccion_temp = (t - tmin) / max(4.0, tmax - tmin)
        fraccion_lluvia = min(1.0, max(0.0, p / 100.0)) if p is not None else 0
        cod_temp = color_temperatura(t)
        temp_txt, lluvia_txt = f"{t:.0f}°", num(p, "%")
        etiqueta = f"lluvia {lluvia_txt}" if interior >= 46 else f"☂ {lluvia_txt}"
        fijo = 5 + 1 + len(temp_txt) + 1 + 2 + ancho_texto(etiqueta) + 1
        if interior >= fijo + 8:
            # Una línea por hora con las dos barras etiquetadas.
            para_barras = interior - fijo
            barra_temp = max(1, round(para_barras // 2 * fraccion_temp))
            barra_lluvia = round((para_barras - para_barras // 2)
                                 * fraccion_lluvia)
            lineas.append([
                (f"{hh} ", None), (temp_txt, "1;" + cod_temp), (" ", None),
                ("━" * barra_temp, cod_temp),
                (f"  {etiqueta} ", None), ("━" * barra_lluvia, B_AZUL)])
        else:
            # Caja angosta: dos renglones por hora, nunca cortado.
            fijo_temp = 5 + 1 + len(temp_txt) + 1
            max_temp = max(0, interior - fijo_temp)
            barra_temp = min(max_temp,
                             max(1, round(max_temp * fraccion_temp)))
            lineas.append([
                (f"{hh} ", None), (temp_txt, "1;" + cod_temp), (" ", None),
                ("━" * barra_temp, cod_temp)])
            fijo_lluvia = 6 + 1 + len(lluvia_txt) + 1
            max_lluvia = max(0, interior - fijo_lluvia)
            barra_lluvia = min(max_lluvia, round(max_lluvia * fraccion_lluvia))
            lineas.append([
                ("      ☂ ", None), (lluvia_txt, "1;" + B_AZUL), (" ", None),
                ("━" * barra_lluvia, B_AZUL)])
    return caja("Próximas horas", C_MAG, lineas, ancho_caja)

def seccion_dias(datos, ancho_caja):
    interior = max(1, ancho_caja - 4)
    lineas = []
    for nombre, ic, mn, mx, prob, desc in datos["dias"]:
        spans = [(f"{nombre:<8} {ic} ", None), (mn, C_AZUL), ("/", None),
                 (mx, C_ROJO), (f" {prob} {desc}", None)]
        if ancho_spans(spans) <= interior:
            lineas.append(spans)
        else:
            lineas.append([(f"{nombre:<8} {ic} ", None), (mn, C_AZUL),
                           ("/", None), (mx, C_ROJO), (f" {prob}", None)])
            lineas.extend(envolver([(f"         {desc}", None)], interior)
                          if interior > 12 else
                          envolver([(desc, None)], interior))
    return caja("Próximos 7 días", C_AZUL, lineas, ancho_caja)

def secciones(datos, ancho_total):
    """Todas las cajas como líneas virtuales de ancho exacto.
    Angosta: apiladas (vertical primero). Ancha (≥100): dos
    columnas, alerta a todo lo ancho arriba."""
    def texto(titulo, color, textos, w):
        interior = max(1, w - 4)
        lineas = []
        for t in textos:
            lineas.extend(envolver([(t, None)], interior))
        return caja(titulo, color, lineas, w)

    credito = "Mismos datos que la web · Página gestionada por Genaro Mateos Castro"
    if ancho_total < 100:
        w = ancho_total
        cajas = []
        if datos["alerta"]:
            cajas.append(texto("AVISO PARA TEMPOAL", C_ROJO,
                               datos["alerta"], w))
        cajas.append(seccion_ahora(datos, w))
        if datos["interpretacion"]:
            cajas.append(texto("Cómo viene el día", C_CIAN,
                               [datos["interpretacion"]], w))
        if datos["bloques"]:
            cajas.append(texto("Hoy por bloques", C_VERDE,
                               datos["bloques"], w))
        if datos["proximas"]:
            cajas.append(seccion_proximas(datos, w))
        cajas.append(seccion_dias(datos, w))
        cajas.append(texto("", C_GRIS, [credito], w))
        salida = []
        for i, cj in enumerate(cajas):
            if i: salida.append([("", None)])
            salida.extend(cj)
        return salida

    # Dos columnas: izquierda ahora/interpretación/bloques,
    # derecha próximas horas/7 días/crédito.
    hueco = 1
    w_izq = (ancho_total - hueco) * 52 // 100
    w_der = ancho_total - hueco - w_izq
    salida = []
    if datos["alerta"]:
        salida.extend(texto("AVISO PARA TEMPOAL", C_ROJO,
                            datos["alerta"], ancho_total))
        salida.append([("", None)])
    izq = [seccion_ahora(datos, w_izq)]
    if datos["interpretacion"]:
        izq.append(texto("Cómo viene el día", C_CIAN,
                         [datos["interpretacion"]], w_izq))
    if datos["bloques"]:
        izq.append(texto("Hoy por bloques", C_VERDE, datos["bloques"], w_izq))
    der = []
    if datos["proximas"]:
        der.append(seccion_proximas(datos, w_der))
    der.append(seccion_dias(datos, w_der))
    der.append(texto("", C_GRIS, [credito], w_der))

    def apilar(cajas):
        out = []
        for i, cj in enumerate(cajas):
            if i: out.append(None)
            out.extend(cj)
        return out
    col_izq, col_der = apilar(izq), apilar(der)
    for i in range(max(len(col_izq), len(col_der))):
        a = col_izq[i] if i < len(col_izq) else None
        b = col_der[i] if i < len(col_der) else None
        spans = list(a) if a else [(" " * w_izq, None)]
        if a and ancho_spans(spans) < w_izq:
            spans.append((" " * (w_izq - ancho_spans(spans)), None))
        spans.append((" " * hueco, None))
        if b: spans.extend(b)
        salida.append(spans)
    return salida

def encabezado(datos, w):
    titulo = recortar(f" {datos['icono']} ClimaTempoal · AL MOMENTO ",
                      max(0, w - 4))
    relleno = w - 2 - ancho_texto(titulo)
    dentro = ("Protección Civil de Tempoal" if w >= 31
              else "Protección Civil")
    dentro = recortar(dentro, max(0, w - 4))
    return [
        [("╭─", C_AZUL), (titulo, C_BLANCO),
         ("─" * max(0, relleno - 1) + "╮", C_AZUL)],
        [("│ ", C_AZUL), (dentro, C_GRIS),
         (" " * max(0, w - 4 - ancho_texto(dentro)), None), (" │", C_AZUL)],
        [("╰" + "─" * (w - 2) + "╯", C_AZUL)],
    ]

def render_spans(spans):
    if not USAR_COLOR:
        return "".join(t for t, _ in spans)
    return "".join(f"\033[{cod}m{t}\033[0m" if cod else t
                   for t, cod in spans)

class Terminal:
    """Pantalla alterna + teclas en crudo, solo ANSI/stdlib.
    Unix/Termux/a-Shell: termios. Windows: msvcrt + VT.
    Restaura siempre al salir, pase lo que pase."""

    def __init__(self):
        self.es_windows = os.name == "nt"
        self._termios = None
        self._antes = None
        self._fd = None
        self.activa = False

    def entrar(self):
        if self.es_windows:
            self._activar_vt_windows()
        else:
            try:
                import termios, tty
                self._fd = sys.stdin.fileno()
                self._antes = termios.tcgetattr(self._fd)
                self._termios = termios
                tty.setraw(self._fd)
            except Exception:
                # a-Shell u otro entorno sin termios útil: se sigue
                # en modo normal; las teclas pueden pedir Enter.
                self._antes = None
        # Pantalla alterna, ocultar cursor, rueda del ratón (SGR).
        sys.stdout.write("\033[?1049h\033[?25l\033[?1000h\033[?1006h\033[2J")
        sys.stdout.flush()
        self.activa = True

    def salir(self):
        if not self.activa:
            return
        self.activa = False
        try:
            sys.stdout.write("\033[?1006l\033[?1000l\033[?25h\033[?1049l")
            sys.stdout.flush()
        except Exception:
            pass
        if self._antes is not None and self._termios is not None:
            try:
                self._termios.tcsetattr(self._fd, self._termios.TCSADRAIN,
                                        self._antes)
            except Exception:
                pass
            self._antes = None

    def _activar_vt_windows(self):
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            modo = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(modo)):
                # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
                kernel32.SetConsoleMode(handle, modo.value | 0x0004)
        except Exception:
            pass

    def leer_tecla(self, espera=0.1):
        """Devuelve una tecla ('q', 'arriba', 'abajo', 'pgup',
        'pgdn', 'inicio', 'fin', 'esc', 'ctrl-c', 'rueda-abajo',
        'rueda-arriba', ...) o None si no hubo tecla en `espera`."""
        if self.es_windows:
            return self._leer_windows(espera)
        return self._leer_unix(espera)

    def _leer_unix(self, espera):
        import select
        try:
            fd = sys.stdin.fileno()
        except Exception:
            time.sleep(espera); return None
        try:
            listos, _, _ = select.select([fd], [], [], espera)
        except Exception:
            time.sleep(espera); return None
        if not listos:
            return None
        try:
            datos = os.read(fd, 64)
        except Exception:
            return "esc"
        if not datos:
            return "esc"
        return self._interpretar(datos)

    @staticmethod
    def _interpretar(datos):
        if datos.startswith(b"\x1b[<"):  # ratón SGR: rueda 64/65
            m = re.match(rb"\x1b\[<(\d+);", datos)
            if m:
                boton = int(m.group(1))
                if boton == 64: return "rueda-abajo"
                if boton == 65: return "rueda-arriba"
            return None
        secuencias = {
            b"\x1b[A": "arriba", b"\x1b[B": "abajo",
            b"\x1bOA": "arriba", b"\x1bOB": "abajo",
            b"\x1b[5~": "pgup", b"\x1b[6~": "pgdn",
            b"\x1b[H": "inicio", b"\x1b[F": "fin",
            b"\x1bOH": "inicio", b"\x1bOF": "fin",
            b"\x1b[1~": "inicio", b"\x1b[4~": "fin",
        }
        for seq, tecla in secuencias.items():
            if datos.startswith(seq):
                return tecla
        if datos == b"\x1b":
            return "esc"
        if datos.startswith(b"\x03"):
            return "ctrl-c"
        try:
            return datos.decode("utf-8", "ignore")[:1].lower() or None
        except Exception:
            return None

    def _leer_windows(self, espera):
        import msvcrt
        fin = time.time() + espera
        while time.time() < fin:
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):  # tecla especial
                    codigo = msvcrt.getwch()
                    return {"H": "arriba", "P": "abajo", "I": "pgup",
                            "Q": "pgdn", "G": "inicio", "O": "fin"}.get(codigo)
                if ch == "\x1b":
                    return "esc"
                if ch == "\x03":
                    return "ctrl-c"
                return ch.lower()
            time.sleep(0.02)
        return None

def dibujar(datos, scroll, estado=""):
    """Un cuadro completo: encabezado fijo, cajas con scroll, pie.
    Devuelve (texto ANSI, scroll_máximo)."""
    tam = shutil.get_terminal_size()
    w, h = max(20, tam.columns), max(8, tam.lines)
    cab = encabezado(datos, w)
    cuerpo = secciones(datos, w)
    alto_vista = max(1, h - len(cab) - 1)
    max_scroll = max(0, len(cuerpo) - alto_vista)
    scroll = min(scroll, max_scroll)

    if estado:
        pie = f" {estado}"
    elif w >= 52:
        pie = " ↑↓ / j k: desplazar · r: actualizar · q: salir"
    elif w >= 34:
        pie = " ↑↓ desplazar · r actualizar · q salir"
    else:
        pie = " ↑↓ · r · q salir"
    if max_scroll and not estado:
        pct = round(100 * scroll / max_scroll) if max_scroll else 100
        marca = f"{pct}% "
        if ancho_texto(pie) + len(marca) + 1 <= w:
            pie += " " * (w - ancho_texto(pie) - len(marca)) + marca
    pie = recortar(pie, w)

    visibles = cuerpo[scroll:scroll + alto_vista]
    lineas = cab + visibles
    while len(lineas) < h - 1:
        lineas.append([("", None)])
    texto = ["\033[H"]
    for spans in lineas[:h - 1]:
        texto.append(render_spans(spans) + "\033[K\r\n")
    texto.append(c(C_GRIS, pie) + "\033[K")
    return "".join(texto), max_scroll

def correr_tui(datos):
    term = Terminal()
    scroll = 0
    estado = ""
    tam_antes = shutil.get_terminal_size()
    try:
        term.entrar()
        while True:
            tam = shutil.get_terminal_size()
            if tam != tam_antes:  # zoom/resize: limpiar y redibujar
                tam_antes = tam
                sys.stdout.write("\033[2J")
            cuadro, max_scroll = dibujar(datos, scroll, estado)
            scroll = min(scroll, max_scroll)
            sys.stdout.write(cuadro)
            sys.stdout.flush()
            estado = ""
            tecla = term.leer_tecla(0.1)
            if tecla is None:
                continue
            pagina = max(1, tam.lines - 6)
            if tecla in ("q", "esc", "ctrl-c"):
                break
            elif tecla in ("abajo", "j"):
                scroll = min(scroll + 1, max_scroll)
            elif tecla in ("arriba", "k"):
                scroll = max(0, scroll - 1)
            elif tecla in ("pgdn", " "):
                scroll = min(scroll + pagina, max_scroll)
            elif tecla == "pgup":
                scroll = max(0, scroll - pagina)
            elif tecla == "inicio":
                scroll = 0
            elif tecla == "fin":
                scroll = max_scroll
            elif tecla == "rueda-abajo":
                scroll = min(scroll + 3, max_scroll)
            elif tecla == "rueda-arriba":
                scroll = max(0, scroll - 3)
            elif tecla == "r":
                cuadro, _ = dibujar(datos, scroll,
                                    "Actualizando datos de Tempoal…")
                sys.stdout.write(cuadro); sys.stdout.flush()
                try:
                    datos, _ = cargar()
                    estado = "Datos actualizados."
                except Exception:
                    estado = "Sin conexión: se quedan los datos anteriores."
    except KeyboardInterrupt:
        pass
    finally:
        term.salir()
    return 0

AYUDA = """ClimaTempoal en tu terminal — el clima de Tempoal, Veracruz.

Uso:
  climatempoal              Abre la interfaz gráfica de terminal:
                            cajas, temperatura en grande y gráfica
                            de próximas horas. Teclas: ↑↓ o j/k para
                            desplazar, r para actualizar, q para salir.
  climatempoal --simple     Muestra el clima en texto simple.
  climatempoal --help       Muestra esta ayuda.
  climatempoal --version    Muestra la versión.

Web: https://nanarro.github.io/ClimaTempoal/
Página gestionada por Genaro Mateos Castro."""

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("--help", "-h", "ayuda"):
        print(AYUDA); return 0
    if args and args[0] in ("--version", "-v", "version"):
        print(f"ClimaTempoal {VERSION}"); return 0
    simple = bool(args and args[0] in ("--simple", "-s"))
    interactiva = (sys.stdout.isatty() and sys.stdin.isatty()
                   and os.environ.get("TERM", "") != "dumb")

    if interactiva and not simple:
        print("☂ ClimaTempoal · descargando datos de Tempoal...")
    try:
        datos, _ = cargar()
    except Exception as e:
        print(ROJO(f"✗ Sin conexión con Open-Meteo: {e}"))
        return 1
    if simple or not interactiva:
        return imprimir_simple(datos)
    return correr_tui(datos)

if __name__ == "__main__":
    # Windows: la consola a veces no es UTF-8 y los iconos salen mal.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main())
