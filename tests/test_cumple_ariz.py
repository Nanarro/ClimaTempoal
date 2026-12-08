import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from src.cumple_ariz import (  # noqa: E402
    fecha_cumple_ariz,
    generar_caption_cumple_ariz,
    generar_tarjeta_cumple_ariz,
    resumir_cumple_ariz,
)
from src.narrador import (  # noqa: E402
    construir_prompt_cumple_ariz,
    validar_interpretacion_cumple_ariz,
)


def datos_sinteticos():
    tiempos = [f"2026-12-29T{h:02d}:00" for h in range(24)]
    hourly = {"time": tiempos}
    # Tres miembros: fresco, templado y frío.
    bases = [18, 22, 12]
    for j, base in enumerate(bases, start=1):
        sufijo = "" if j == 1 else f"_member{j - 1:02d}"
        hourly["temperature_2m" + sufijo] = [
            base - 2 if h < 12 else base + 3 if h < 18 else base
            for h in range(24)
        ]
        hourly["apparent_temperature" + sufijo] = [
            v - 1 for v in hourly["temperature_2m" + sufijo]
        ]
        hourly["precipitation" + sufijo] = [0.0] * 24
        hourly["wind_speed_10m" + sufijo] = [5.0] * 24
    return {
        "hourly": hourly,
        "daily": {
            "time": ["2026-12-29"],
            "temperature_2m_min": [14],
            "temperature_2m_min_member01": [18],
            "temperature_2m_min_member02": [8],
            "temperature_2m_max": [24],
            "temperature_2m_max_member01": [28],
            "temperature_2m_max_member02": [16],
        },
    }


class TestCumpleAriz(unittest.TestCase):
    def test_fecha_proxima(self):
        self.assertEqual(fecha_cumple_ariz(date(2026, 12, 7)),
                         date(2026, 12, 29))
        self.assertEqual(fecha_cumple_ariz(date(2026, 12, 30)),
                         date(2027, 12, 29))

    def test_resumen_bloques_y_frio(self):
        resumen = resumir_cumple_ariz(
            datos_sinteticos(), hoy=date(2026, 12, 7))
        self.assertIsNotNone(resumen)
        self.assertEqual(resumen["dias_faltan"], 22)
        self.assertEqual(resumen["bloques"]["manana"]["mediana"], 16)
        self.assertEqual(resumen["bloques"]["tarde"]["mediana"], 21)
        self.assertEqual(resumen["bloques"]["noche"]["mediana"], 18)
        self.assertEqual(resumen["prob_frio"], 33)
        self.assertEqual(resumen["prob_muy_frio"], 33)
        self.assertEqual(len(resumen["distribucion_noche"]), 10)

    def test_sin_fecha_no_inventa(self):
        datos = datos_sinteticos()
        datos["hourly"]["time"] = [
            t.replace("2026-12-29", "2026-12-28")
            for t in datos["hourly"]["time"]
        ]
        self.assertIsNone(resumir_cumple_ariz(
            datos, hoy=date(2026, 12, 7)))

    def test_tarjeta_y_caption(self):
        resumen = resumir_cumple_ariz(
            datos_sinteticos(), hoy=date(2026, 12, 7))
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "cumple.png")
            self.assertEqual(
                generar_tarjeta_cumple_ariz(resumen, ruta), ruta)
            self.assertGreater(os.path.getsize(ruta), 10000)
        caption = generar_caption_cumple_ariz(
            resumen, "La noche se ve fresca, con chamarra ligera.")
        self.assertIn("cumple de Ariz", caption)
        self.assertIn("Todavía faltan 22 días", caption)
        self.assertIn("15 grados o menos", caption)
        self.assertIn("En palabras simples", caption)
        self.assertNotIn("Felicidades", caption)
        self.assertNotIn("≤", caption)
        self.assertNotIn("ensemble", caption.lower())
        self.assertNotIn("GFS", caption)
        self.assertNotIn("mínima", caption.lower())
        self.assertLessEqual(len(caption), 1000)

    def test_prompt_usa_solo_resumen(self):
        resumen = resumir_cumple_ariz(
            datos_sinteticos(), hoy=date(2026, 12, 7))
        prompt = construir_prompt_cumple_ariz(resumen)
        self.assertIn("Todavía faltan 22 días", prompt)
        self.assertIn("No felicites todavía", prompt)
        self.assertIn("No uses palabras técnicas", prompt)
        self.assertNotIn("2026", prompt)
        self.assertTrue(validar_interpretacion_cumple_ariz(
            "Lleva una chamarra ligera y disfruta la noche.", resumen))
        self.assertFalse(validar_interpretacion_cumple_ariz(
            "¡Felicidades a Ariz! La mínima será de 17 grados.", resumen))
        self.assertFalse(validar_interpretacion_cumple_ariz(
            "El ensemble marca frío.", resumen))


if __name__ == "__main__":
    unittest.main()
