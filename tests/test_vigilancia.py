import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from src.vigilancia import detectar_eventos, formatear_aviso

TZ = ZoneInfo("America/Mexico_City")


def datos_base(tmax=(29, 24, 18, 21), tmin=(20, 15, 11, 13),
               lluvia_mm=(0, 8, 0, 0), lluvia_prob=(10, 100, 0, 20),
               rafagas=(15, 32, 17, 15), codigo=(1, 80, 2, 1)):
    fechas = ["2026-12-13", "2026-12-14", "2026-12-15", "2026-12-16"]
    horas, temp, prob, precip, cod, viento, direc, raf, vis = [], [], [], [], [], [], [], [], []
    for f in fechas:
        for hh in range(24):
            horas.append(f"{f}T{hh:02d}:00")
            temp.append(18.0); prob.append(0); precip.append(0.0)
            cod.append(1); viento.append(8.0); direc.append(0)
            raf.append(15.0); vis.append(20000)
    return {
        "hourly": {
            "time": horas, "temperature_2m": temp,
            "apparent_temperature": temp,
            "precipitation_probability": prob, "precipitation": precip,
            "weather_code": cod, "wind_speed_10m": viento,
            "wind_direction_10m": direc, "wind_gusts_10m": raf,
            "surface_pressure": [1010] * len(horas),
            "visibility": vis, "uv_index": [5] * len(horas),
        },
        "daily": {
            "time": fechas, "weather_code": list(codigo),
            "temperature_2m_max": list(tmax),
            "temperature_2m_min": list(tmin),
            "apparent_temperature_max": list(tmax),
            "apparent_temperature_min": list(tmin),
            "uv_index_max": [6, 5, 6, 6],
            "precipitation_sum": list(lluvia_mm),
            "precipitation_probability_max": list(lluvia_prob),
            "wind_speed_10m_max": [12, 16, 10, 10],
            "wind_gusts_10m_max": list(rafagas),
            "wind_direction_10m_dominant": [90, 320, 350, 90],
        },
    }


class TestVigilancia(unittest.TestCase):
    def setUp(self):
        self.ahora = datetime(2026, 12, 14, 10, 0, tzinfo=TZ)

    def test_frente_es_hoy_y_manana_solo_frio(self):
        eventos = detectar_eventos(datos_base(), self.ahora)
        frente = [e for e in eventos if e["tipo"] == "frente_frio"]
        self.assertEqual([e["fecha"] for e in frente], ["2026-12-14"])
        frio = [e for e in eventos if e["tipo"] == "frio"]
        self.assertIn("2026-12-15", [e["fecha"] for e in frio])

    def test_detecta_lluvia_importante_hoy(self):
        tipos = {e["tipo"] for e in detectar_eventos(datos_base(), self.ahora)}
        self.assertIn("lluvia_importante", tipos)

    def test_dia_tranquilo_sin_eventos(self):
        d = datos_base(tmax=(28, 28, 29, 28), tmin=(19, 19, 20, 19),
                       lluvia_mm=(0, 0, 0, 0), lluvia_prob=(0, 0, 0, 0),
                       rafagas=(12, 12, 12, 12), codigo=(1, 1, 1, 1))
        self.assertEqual(detectar_eventos(d, self.ahora), [])

    def test_cambio_brusco_lluvia(self):
        snap = {"2026-12-15": {"lluvia_prob": 10, "tmax": 18}}
        d = datos_base(lluvia_prob=(10, 0, 85, 0))
        tipos = {e["tipo"] for e in detectar_eventos(d, self.ahora, snap)}
        self.assertIn("cambio_brusco_lluvia", tipos)

    def test_aviso_en_palabras_simples(self):
        ev = detectar_eventos(datos_base(), self.ahora)
        texto = formatear_aviso(ev, self.ahora)
        self.assertIn("AVISO", texto)
        self.assertIn("👉", texto)


if __name__ == "__main__":
    unittest.main()


class TestRioYCalor(unittest.TestCase):
    def setUp(self):
        self.ahora = datetime(2026, 12, 14, 10, 0, tzinfo=TZ)

    def rio(self, caudal, fecha="2026-12-15"):
        return {"daily": {"time": ["2026-12-14", fecha],
                          "river_discharge": [50, caudal]}}

    def test_rio_normal_sin_evento(self):
        from src.vigilancia import detectar_rio
        self.assertEqual(detectar_rio(self.rio(120), datos_base(), self.ahora), [])

    def test_rio_crecido_severidades(self):
        from src.vigilancia import detectar_rio
        for caudal, sev in [(320, 1), (500, 2), (700, 3)]:
            ev = detectar_rio(self.rio(caudal), datos_base(), self.ahora)
            self.assertEqual(ev[0]["severidad"], sev)
            self.assertNotIn("m3/s", ev[0]["detalle"])  # público sin tecnicismos
            self.assertIn("m3/s", ev[0]["detalle_tecnico"])

    def test_lluvia_acumulada_sube_nivel(self):
        from src.vigilancia import detectar_rio
        d = datos_base(lluvia_mm=(0, 30, 30, 30))
        ev = detectar_rio(self.rio(320), d, self.ahora)
        self.assertEqual(ev[0]["severidad"], 2)

    def test_inundacion_pluvial_sin_rio(self):
        from src.vigilancia import detectar_rio
        d = datos_base(lluvia_mm=(0, 50, 50, 50))
        ev = detectar_rio(self.rio(100), d, self.ahora)
        self.assertEqual(ev[0]["tipo"], "inundacion_pluvial")

    def test_calor_extremo_severo_y_golpe(self):
        d = datos_base(tmax=(30, 41, 40, 30), tmin=(20, 24, 24, 20),
                       lluvia_mm=(0, 0, 0, 0), lluvia_prob=(0, 0, 0, 0),
                       rafagas=(10, 10, 10, 10), codigo=(1, 1, 1, 1))
        ev = [e for e in detectar_eventos(d, self.ahora)
              if e["tipo"] == "calor_extremo"]
        self.assertTrue(ev and ev[0]["severidad"] == 3)
        self.assertIn("golpe de calor", ev[0]["preparar"])
