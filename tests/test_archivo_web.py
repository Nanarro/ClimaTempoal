import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from src.archivo_web import registrar_tarjeta_web  # noqa: E402


class TestArchivoWeb(unittest.TestCase):
    def _tarjeta(self, carpeta):
        ruta = os.path.join(carpeta, "tarjeta_clima.png")
        Image.new("RGB", (1200, 800), (20, 40, 80)).save(ruta)
        return ruta

    def test_registra_solo_imagen_y_manifiesto(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = self._tarjeta(tmp)
            ahora = datetime(2026, 12, 10, 6, 0, 5,
                             tzinfo=timezone(timedelta(hours=-6)))
            entrada = registrar_tarjeta_web(
                ruta, base_dir=tmp, ahora=ahora,
                run_id="12345", run_number=174, run_attempt="1")

            self.assertEqual(
                entrada["file"],
                "archive/cards/2026-12-10_060005_174.jpg")
            self.assertTrue(os.path.exists(
                os.path.join(tmp, "docs", entrada["file"])))
            with open(os.path.join(tmp, "docs", "archive", "cards.json"),
                      encoding="utf-8") as archivo:
                manifiesto = json.load(archivo)
            self.assertEqual(manifiesto["cards"], [entrada])

    def test_no_duplica_la_misma_corrida(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = self._tarjeta(tmp)
            ahora = datetime(2026, 12, 10, 6, 0, 5,
                             tzinfo=timezone(timedelta(hours=-6)))
            primera = registrar_tarjeta_web(
                ruta, base_dir=tmp, ahora=ahora,
                run_id="12345", run_number=174, run_attempt="1")
            segunda = registrar_tarjeta_web(
                ruta, base_dir=tmp, ahora=ahora,
                run_id="12345", run_number=174, run_attempt="1")
            self.assertEqual(primera, segunda)
            carpeta = os.path.join(tmp, "docs", "archive", "cards")
            self.assertEqual(len(os.listdir(carpeta)), 1)

    def test_sin_tarjeta_no_inventa_registro(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(registrar_tarjeta_web(
                os.path.join(tmp, "no-existe.png"), base_dir=tmp))
            self.assertFalse(os.path.exists(
                os.path.join(tmp, "docs", "archive", "cards.json")))


if __name__ == "__main__":
    unittest.main()
