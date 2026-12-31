#!/usr/bin/env python3
"""Fusiona archivos de estado en conflicto durante un rebase.

30 dic 2026: el workflow de alertas falló al guardar el estado en
el repo. Reintentar el mismo rebase no basta si otro workflow
commiteó el mismo JSON mientras tanto: el rebase choca igual las
tres veces y el anti-spam se pierde, duplicando el aviso en la
siguiente corrida.

Este script resuelve los conflictos conocidos fusionando por
significado, no eligiendo un lado:
- alertas-estado.json: unión de «avisados» (severidad mayor),
  snapshot y hora de la revisión más nueva.
- facebook-estado.json: unión de claves; si una clave choca se
  prefiere la que trae post_id (publicación ya registrada).
- alerta-actual.json / interpretacion.json: la versión más nueva.
- archive/cards.json: unión de tarjetas por archivo.
Cualquier otro archivo en conflicto se deja intacto y el script
sale con error para que el workflow no empuje algo a medias.
"""
import json
import subprocess
import sys


def _stage(n, ruta):
    r = subprocess.run(["git", "show", f":{n}:{ruta}"],
                       capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def _json(texto):
    try:
        return json.loads(texto) if texto else None
    except Exception:
        return None


def fusionar_alertas(a, b):
    avisados = dict(a.get("avisados") or {})
    for k, v in (b.get("avisados") or {}).items():
        avisados[k] = max(avisados.get(k, 0), v)
    nuevo = a if (a.get("ultima_revision") or "") >= \
        (b.get("ultima_revision") or "") else b
    return {"avisados": avisados,
            "snapshot": nuevo.get("snapshot") or {},
            "ultima_revision": nuevo.get("ultima_revision")}


def fusionar_facebook(a, b):
    salida = dict(a)
    for k, v in b.items():
        if k not in salida:
            salida[k] = v
        elif isinstance(v, dict) and v.get("post_id") and \
                not (isinstance(salida[k], dict)
                     and salida[k].get("post_id")):
            salida[k] = v
    return salida


def fusionar_cards(a, b):
    por_archivo = {}
    for tarjeta in (a.get("cards") or []) + (b.get("cards") or []):
        por_archivo[tarjeta.get("file")] = tarjeta
    tarjetas = sorted(por_archivo.values(),
                      key=lambda t: t.get("sent_at") or "",
                      reverse=True)
    return {"cards": tarjetas}


def _mas_nuevo(a, b, campo):
    return a if (a.get(campo) or "") >= (b.get(campo) or "") else b


FUSIONADORES = {
    "docs/data/alertas-estado.json": fusionar_alertas,
    "docs/data/facebook-estado.json": fusionar_facebook,
    "docs/archive/cards.json": fusionar_cards,
    "docs/data/alerta-actual.json":
        lambda a, b: _mas_nuevo(a, b, "actualizada"),
    "docs/data/interpretacion.json":
        lambda a, b: _mas_nuevo(a, b, "generated_at"),
}


def resolver(ruta):
    """True si el conflicto de ruta quedó resuelto y agregado."""
    fusionador = FUSIONADORES.get(ruta)
    if fusionador is None:
        return False
    a = _json(_stage(2, ruta))
    b = _json(_stage(3, ruta))
    if a is None and b is None:
        return False
    if a is None or b is None:
        resultado = a if b is None else b
    else:
        resultado = fusionador(a, b)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=1)
        f.write("\n")
    subprocess.run(["git", "add", ruta], check=True)
    return True


def main():
    r = subprocess.run(["git", "diff", "--name-only",
                        "--diff-filter=U"],
                       capture_output=True, text=True)
    rutas = [x for x in r.stdout.splitlines() if x.strip()]
    sin_resolver = [x for x in rutas if not resolver(x)]
    if sin_resolver:
        print("Conflictos sin fusionador conocido: "
              + ", ".join(sin_resolver), file=sys.stderr)
        return 1
    if rutas:
        print("Estado fusionado sin perder anti-spam: "
              + ", ".join(rutas))
    return 0


if __name__ == "__main__":
    sys.exit(main())
