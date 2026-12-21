#!/usr/bin/env python3
# ClimaTempoal en terminal — mismos datos que la web
# https://nanarro.github.io/ClimaTempoal/
# Solo biblioteca estándar: funciona en Termux sin instalar nada extra.
# Pensado en vertical y adaptable: lee el ancho real en cada corrida
# y reacomoda todo según el zoom, sin ancho fijo.
import json, math, os, re, shutil, sys, textwrap, urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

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
USAR_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ
def c(code, s): return f"\033[{code}m{s}\033[0m" if USAR_COLOR else s
AZUL=lambda s:c("1;34",s); CIAN=lambda s:c("1;36",s); ROJO=lambda s:c("1;31",s)
AMAR=lambda s:c("1;33",s); VERDE=lambda s:c("1;32",s); GRIS=lambda s:c("2;37",s)
BLANCO=lambda s:c("1;37",s); MAG=lambda s:c("1;35",s)
# Barras sin negrita: el cian en negrita se veía blanco en Termux.
BARRA_AZUL=lambda s:c("34",s); BARRA_CIAN=lambda s:c("36",s)
BARRA_AMAR=lambda s:c("33",s); BARRA_ROJO=lambda s:c("31",s)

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
    return DIRS[round((grados or 0)/45) % 8]
DIAS = ["lun","mar","mié","jue","vie","sáb","dom"]

ANSI = re.compile(r"\033\[[0-9;]*m")
def visible(s): return len(ANSI.sub("", s))

def bajar(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "ClimaTempoal-Termux", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))

def bajar_seguro(url):
    try: return bajar(url)
    except Exception: return None

def ancho():
    # Adaptable al zoom: ancho real de la terminal en cada corrida.
    # Sin mínimo artificial: con zoom grande puede bajar de 30.
    try: cols = shutil.get_terminal_size().columns
    except OSError: cols = 44
    return max(24, min(cols, 88))

def num(v, sufijo=""):
    return "—" if v is None else f"{v:.0f}{sufijo}"

def caja(titulo, lineas, color=AZUL):
    # Sin borde derecho: los iconos anchos descuadran cualquier cierre
    # a la derecha. Estilo fastfetch, solo barra izquierda.
    w = ancho() - 4  # "│ " + margen de seguridad
    print(color("╭─ ") + color(titulo))
    for ln in lineas:
        if "\033" in ln or "━" in ln:
            # Ya viene medida para caber; no se parte.
            print(color("│ ") + ln); continue
        for parte in textwrap.wrap(ln, w, break_long_words=False,
                                   break_on_hyphens=False) or [""]:
            print(color("│ ") + parte)
    print(color("╰─"))

def empaquetar(segmentos, sangria="  "):
    """Junta datos cortos en líneas que sí caben, según el zoom."""
    limite = ancho() - 2
    linea = ""
    for seg in segmentos:
        if not seg: continue
        candidato = seg if not linea else linea + "  " + seg
        if visible(candidato) <= limite:
            linea = candidato
        else:
            if linea: print(sangria + linea)
            linea = seg
    if linea: print(sangria + linea)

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
        return (datetime.now(timezone.utc) - t).total_seconds() < horas*3600
    except ValueError:
        return False

def main():
    # Todo en paralelo: la terminal no espera una descarga tras otra.
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_clima = pool.submit(bajar, API)
        f_ens = pool.submit(bajar_seguro, ENSEMBLE)
        f_interp = pool.submit(bajar_seguro, f"{BASE}/interpretacion.json")
        f_alerta = pool.submit(bajar_seguro, f"{BASE}/alerta-actual.json")
        try:
            clima = f_clima.result()
        except Exception as e:
            print(ROJO(f"✗ Sin conexión con Open-Meteo: {e}")); return 1
        ens, interp, alerta = f_ens.result(), f_interp.result(), f_alerta.result()

    cur, dia, hora = clima["current"], clima["daily"], clima["hourly"]
    ic, desc = icono(cur["weather_code"])
    hoy = dia["time"][0]
    dato_hora = (cur.get("time") or "")[11:16]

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

    if alerta and alerta.get("eventos") and vigente(alerta.get("actualizada")):
        lineas = []
        for e in alerta["eventos"]:
            lineas.append(f"{e.get('titulo','Aviso')}: {e.get('detalle','')}")
            if e.get("preparar"):
                lineas.append(f"Prepárense: {e['preparar']}")
        caja("AVISO PARA TEMPOAL", lineas, ROJO); print()

    # Bloques de hoy primero en silencio: la confianza va arriba,
    # igual que en la tarjeta de la web.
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

    empaquetar([f"{ic}  {BLANCO(num(cur['temperature_2m'], '°'))}", desc])
    empaquetar([
        f"{GRIS('Sensación')} {num(cur['apparent_temperature'], '°')}",
        f"{GRIS('Humedad')} {num(cur['relative_humidity_2m'], '%')}",
        f"{GRIS('Viento')} {direccion(cur['wind_direction_10m'])} "
        f"{num(cur['wind_speed_10m'])} km/h",
        f"{GRIS('Ráfagas')} {num(cur['wind_gusts_10m'])}",
        f"{GRIS('Hoy')} {AZUL(num(dia['temperature_2m_min'][0], '°'))} / "
        f"{ROJO(num(dia['temperature_2m_max'][0], '°'))}",
        f"{GRIS('Lluvia')} {CIAN(num(dia['precipitation_probability_max'][0], '%'))}",
        f"{GRIS('UV')} {AMAR(num(dia['uv_index_max'][0]))}",
        f"{AMAR('☀')} {(dia['sunrise'][0] or '')[11:16]}",
        f"{MAG('☾')} {(dia['sunset'][0] or '')[11:16]}",
        f"{GRIS('Confianza')} {conf}" if conf else "",
        f"{GRIS('Dato de las')} {dato_hora}" if dato_hora else "",
    ])
    print()

    if interp and interp.get("text") and vigente(interp.get("generated_at")):
        caja("Cómo viene el día", [interp["text"].strip()], CIAN); print()

    lineas = []
    for (nombre, h0, h1, em), res_ens in zip(definiciones, resumenes_ens):
        b = bloque(horas, temps, probs, codes, h0, h1)
        if not b: continue
        t, p_det, cod = b
        # Lluvia del ensemble, como la web; determinista solo de respaldo.
        p = res_ens[0] if res_ens else p_det
        i2, d2 = icono(cod)
        una = f"{em} {nombre}: {i2} {num(t, '°')} · {d2} · lluvia {num(p, '%')}"
        if len(una) <= ancho() - 4:
            lineas.append(una)
        else:
            lineas.append(f"{em} {nombre}: {i2} {num(t, '°')}")
            lineas.append(f"   {d2} · lluvia {num(p, '%')}")
    if lineas:
        caja("Hoy por bloques", lineas, VERDE); print()

    # Próximas 12 horas desde la hora del dato (hora de Tempoal,
    # no la del teléfono si anda en otro lugar).
    ahora_h = int((cur.get("time") or hoy + "T00:00")[11:13])
    prox = [(hora["time"][i][11:16], hora["temperature_2m"][i],
             hora["precipitation_probability"][i])
            for i in range(len(hora["time"]))
            if hora["time"][i] >= hoy + f"T{ahora_h:02d}:00"][:12]
    prox = [p for p in prox if p[1] is not None]
    if prox:
        tmin = min(p[1] for p in prox); tmax = max(p[1] for p in prox)
        lineas = []
        for hh, t, p in prox:
            sufijo = f" {t:.0f}° {num(p, '%')}"
            espacio = ancho() - 2 - 6 - len(sufijo) - 1
            # Escala suave: 1° de diferencia no es barra llena contra mínima.
            fraccion = (t - tmin) / max(4.0, tmax - tmin)
            n = 3 + round(fraccion * max(0, espacio - 3))
            color = (BARRA_AZUL if t < 16 else BARRA_CIAN if t < 24
                     else BARRA_AMAR if t < 32 else BARRA_ROJO)
            lineas.append(f"{hh} {color('━' * n)}{sufijo}")
        caja("Próximas horas", lineas, MAG); print()

    lineas = []
    for i in range(min(7, len(dia["time"]))):
        f = datetime.fromisoformat(dia["time"][i])
        nombre = "Hoy" if i == 0 else DIAS[f.weekday()] + f" {f.day}"
        i2, d2 = icono(dia["weather_code"][i])
        prob = num(dia["precipitation_probability_max"][i], "%")
        base = (f"{nombre:<8} {i2} {num(dia['temperature_2m_min'][i], '°')}/"
                f"{num(dia['temperature_2m_max'][i], '°')} {prob} {d2}")
        temperaturas = (f"{AZUL(num(dia['temperature_2m_min'][i], '°'))}/"
                        f"{ROJO(num(dia['temperature_2m_max'][i], '°'))}")
        if len(base) <= ancho() - 4:
            lineas.append(f"{nombre:<8} {i2} {temperaturas} {prob} {d2}")
        else:
            lineas.append(f"{nombre:<8} {i2} {temperaturas} {prob}")
            lineas.append(f"         {d2}")
    caja("Próximos 7 días", lineas, AZUL)
    print()
    for parte in textwrap.wrap(
            "Mismos datos que la web · Página gestionada por "
            "Genaro Mateos Castro", ancho() - 2):
        print(GRIS("  " + parte))
    print()
    return 0

VERSION = "1.0.0"
AYUDA = """ClimaTempoal en tu terminal — el clima de Tempoal, Veracruz.

Uso:
  climatempoal              Muestra el clima de ahora y los próximos días.
  climatempoal --help       Muestra esta ayuda.
  climatempoal --version    Muestra la versión.

Web: https://nanarro.github.io/ClimaTempoal/
Página gestionada por Genaro Mateos Castro."""

if __name__ == "__main__":
    # Windows: la consola a veces no es UTF-8 y los iconos salen mal.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = sys.argv[1:]
    if args and args[0] in ("--help", "-h", "ayuda"):
        print(AYUDA); sys.exit(0)
    if args and args[0] in ("--version", "-v", "version"):
        print(f"ClimaTempoal {VERSION}"); sys.exit(0)
    sys.exit(main())
