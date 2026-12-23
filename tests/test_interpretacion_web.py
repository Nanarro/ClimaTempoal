import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from src.interpretacion_web import (  # noqa: E402
    guardar_interpretacion_web,
    interpretacion_reciente,
)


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

    def test_reciente_solo_si_menor_de_2_5_horas(self):
        with tempfile.TemporaryDirectory() as tmp:
            tz = timezone(timedelta(hours=-6))
            generado = datetime(2026, 12, 14, 9, 25, tzinfo=tz)
            guardar_interpretacion_web(
                "Texto.", base_dir=tmp, ahora=generado)
            self.assertTrue(interpretacion_reciente(
                base_dir=tmp,
                ahora=datetime(2026, 12, 14, 11, 0, tzinfo=tz)))
            self.assertFalse(interpretacion_reciente(
                base_dir=tmp,
                ahora=datetime(2026, 12, 14, 12, 0, tzinfo=tz)))

    def test_sin_archivo_no_es_reciente(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(interpretacion_reciente(base_dir=tmp))

    def test_texto_vacio_no_sobrescribe(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(guardar_interpretacion_web(
                "   ", base_dir=tmp))
            self.assertFalse(os.path.exists(
                os.path.join(tmp, "docs", "data",
                             "interpretacion.json")))


if __name__ == "__main__":
    unittest.main()


class TestHuellaWeb(unittest.TestCase):
    def test_cambio_material_32_a_27(self):
        from src.interpretacion_web import (_huella_cambio_material,
                                            huella_datos)
        def datos(tmax, lluvia):
            return {"daily": {
                "time": ["2026-12-23", "2026-12-24"],
                "temperature_2m_max": [tmax, 20],
                "temperature_2m_min": [21, 16],
                "precipitation_sum": [lluvia, 0],
                "precipitation_probability_max": [10, 10],
                "wind_gusts_10m_max": [20, 40]}}
        vieja = huella_datos(datos(32, 0))
        self.assertTrue(_huella_cambio_material(
            vieja, huella_datos(datos(27, 2))))
        self.assertFalse(_huella_cambio_material(
            vieja, huella_datos(datos(32, 0))))


class TestAuditoriaWeb(unittest.TestCase):
    def test_guarda_auditoria_de_fase(self):
        with tempfile.TemporaryDirectory() as tmp:
            auditoria = {"fase": "en_curso", "smn_frente": 14,
                         "smn_fenomeno_norte": True}
            datos = guardar_interpretacion_web(
                "Texto.", base_dir=tmp, auditoria=auditoria)
            self.assertEqual(datos["auditoria"], auditoria)
