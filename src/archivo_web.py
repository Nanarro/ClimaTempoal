"""Archivo público de tarjetas diarias para la web de GitHub Pages.

Solo se guarda la imagen de la tarjeta que ya se envió a Telegram.
No se archiva el reporte de texto, el panorama ni las tarjetas
especiales. La imagen se convierte a JPEG para que el repositorio
no crezca demasiado con un registro diario.
"""

import json
import os
import re
from datetime import datetime

from PIL import Image

from .utils import logger, obtener_hora_mexico


def _texto_seguro(valor, defecto="local"):
    texto = re.sub(r"[^A-Za-z0-9_-]+", "-", str(valor or "")).strip("-")
    return texto or defecto


def _leer_manifiesto(ruta_manifiesto):
    try:
        with open(ruta_manifiesto, "r", encoding="utf-8") as archivo:
            datos = json.load(archivo)
        tarjetas = datos.get("cards") if isinstance(datos, dict) else None
        if isinstance(tarjetas, list):
            return [tarjeta for tarjeta in tarjetas
                    if isinstance(tarjeta, dict) and tarjeta.get("file")]
    except (OSError, ValueError, TypeError):
        pass
    return []


def registrar_tarjeta_web(ruta_tarjeta, base_dir=None, ahora=None,
                          run_id=None, run_number=None, run_attempt=None):
    """Guarda una copia web de la tarjeta y actualiza el manifiesto.

    Devuelve la entrada registrada o None si no se pudo archivar.
    Nunca debe tumbar el envío principal: quien llama decide si
    trata el fallo como advertencia.
    """
    if not ruta_tarjeta or not os.path.exists(ruta_tarjeta):
        logger.warning("⚠️  Archivo web: no existe la tarjeta para guardar")
        return None

    ahora = ahora or obtener_hora_mexico()
    if isinstance(ahora, str):
        ahora = datetime.fromisoformat(ahora)

    base_dir = base_dir or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    carpeta_tarjetas = os.path.join(
        base_dir, "docs", "archive", "cards")
    ruta_manifiesto = os.path.join(
        base_dir, "docs", "archive", "cards.json")
    os.makedirs(carpeta_tarjetas, exist_ok=True)
    os.makedirs(os.path.dirname(ruta_manifiesto), exist_ok=True)

    tarjetas = _leer_manifiesto(ruta_manifiesto)
    run_id_texto = str(run_id) if run_id not in (None, "") else None
    run_attempt_texto = (str(run_attempt)
                         if run_attempt not in (None, "") else None)
    if run_id_texto:
        for tarjeta in tarjetas:
            if (str(tarjeta.get("run_id")) == run_id_texto and
                    str(tarjeta.get("run_attempt") or "") ==
                    (run_attempt_texto or "")):
                logger.info("🗂️  Archivo web: esta corrida ya estaba registrada")
                return tarjeta

    identificador = _texto_seguro(run_number or run_id or "local")
    if run_attempt_texto and run_attempt_texto != "1":
        identificador = f"{identificador}-intento-{_texto_seguro(run_attempt_texto)}"
    nombre = (f"{ahora.strftime('%Y-%m-%d_%H%M%S')}_"
              f"{identificador}.jpg")
    ruta_destino = os.path.join(carpeta_tarjetas, nombre)
    contador = 2
    while os.path.exists(ruta_destino):
        nombre = (f"{ahora.strftime('%Y-%m-%d_%H%M%S')}_"
                  f"{identificador}-{contador}.jpg")
        ruta_destino = os.path.join(carpeta_tarjetas, nombre)
        contador += 1

    with Image.open(ruta_tarjeta) as imagen:
        imagen = imagen.convert("RGB")
        imagen.thumbnail((1200, 1200), Image.LANCZOS)
        imagen.save(ruta_destino, format="JPEG", quality=82,
                    optimize=True, progressive=True)

    try:
        numero_corrida = int(run_number) if run_number not in (None, "") else None
    except (TypeError, ValueError):
        numero_corrida = None

    entrada = {
        "file": f"archive/cards/{nombre}",
        "date": ahora.strftime("%Y-%m-%d"),
        "sent_at": ahora.isoformat(),
        "run_number": numero_corrida,
        "run_id": run_id_texto,
        "run_attempt": run_attempt_texto,
    }
    tarjetas.insert(0, entrada)
    tarjetas.sort(
        key=lambda tarjeta: (
            str(tarjeta.get("sent_at") or ""),
            str(tarjeta.get("file") or ""),
        ),
        reverse=True,
    )

    ruta_temporal = ruta_manifiesto + ".tmp"
    with open(ruta_temporal, "w", encoding="utf-8") as archivo:
        json.dump({"cards": tarjetas}, archivo,
                  ensure_ascii=False, indent=2)
        archivo.write("\n")
    os.replace(ruta_temporal, ruta_manifiesto)

    logger.info(f"🗂️  Tarjeta guardada para la web: {entrada['file']}")
    return entrada
