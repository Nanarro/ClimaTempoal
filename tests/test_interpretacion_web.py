import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from src.interpretacion_web import guardar_interpretacion_web  # noqa: E402


class TestInterpretacionWeb(unittest.TestCase):
    def test_guarda_texto_gemini_para_la_web(self):
        with tempfile.TemporaryDirectory() as tmp:
            ahora = datetime(2026, 12, 9, 9, 15,
                             tzinfo=timezone(timedelta(hours=-6)))
            datos = guardar_interpretacion_web(
                "  Mañana fresca y tarde templada.  ",
                base_dir=tmp,
                ahora=ahora,
                weather_time="2026-12-09T09:15",
            )
            self.assertEqual(datos["text"],
                             "Mañana fresca y tarde templada.")
            self.assertEqual(datos["source"], "Gemini")
            ruta = os.path.join(tmp, "docs", "data",
                                "interpretacion.json")
            with open(ruta, encoding="utf-8") as archivo:
                self.assertEqual(json.load(archivo), datos)

    def test_texto_vacio_no_sobrescribe(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(guardar_interpretacion_web(
                "   ", base_dir=tmp))
            self.assertFalse(os.path.exists(
                os.path.join(tmp, "docs", "data",
                             "interpretacion.json")))


if __name__ == "__main__":
    unittest.main()
