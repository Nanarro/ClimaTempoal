import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from src.vigilancia import (detectar_eventos, diagnosticar_con_ia,
                            formatear_aviso, _texto_publico_valido)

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



class TestFaseFrenteVigilancia(unittest.TestCase):
    """El diagnóstico de avisos no asume que el frente ya pasó."""

    def test_validador_por_fase(self):
        malo = ("Se siente el aire frío que dejó el frente frío "
                "número 14 en Tempoal.")
        self.assertFalse(_texto_publico_valido(malo, "futura"))
        self.assertFalse(_texto_publico_valido(malo, "en_curso"))
        bueno = ("Viene en camino el frente frío número 14 y mañana "
                 "empieza el cambio en Tempoal.")
        self.assertTrue(_texto_publico_valido(bueno, "futura"))
        self.assertFalse(_texto_publico_valido(bueno, "pasada"))

    def test_separar_antier_no_desplaza_indices(self):
        from src.vigilancia import _separar_antier
        fechas = ["2026-12-20", "2026-12-21", "2026-12-22",
                  "2026-12-23", "2026-12-24"]
        datos = {
            "current": {"time": "2026-12-22T06:00"},
            "daily": {"time": fechas,
                      "temperature_2m_max": [30, 21, 20, 14, 15]},
            "hourly": {"time": [f + "T00:00" for f in fechas]},
        }
        out = _separar_antier(datos)
        # daily[0]=ayer, daily[1]=hoy como siempre en vigilancia
        self.assertEqual(out["daily"]["time"][:2],
                         ["2026-12-21", "2026-12-22"])
        self.assertEqual(out["daily_previos"]["time"],
                         ["2026-12-20", "2026-12-21"])
        self.assertEqual(out["hourly"]["time"][0],
                         "2026-12-21T00:00")

    def test_validador_residual_y_otro_futuro(self):
        bueno = ("Hoy sigue el aire frío que dejó el frente "
                 "anterior y viene en camino el frente frío "
                 "número 14 con viento fuerte del norte.")
        self.assertTrue(_texto_publico_valido(
            bueno, "futura", residual_previo=True))
        self.assertFalse(_texto_publico_valido(bueno, "futura"))
        solo_residual = ("Hoy se siente el aire frío que dejó el "
                         "frente frío número 14 en Tempoal.")
        self.assertFalse(_texto_publico_valido(
            solo_residual, "futura", residual_previo=True))

    def test_frente_manana_no_es_ya_paso(self):
        # Evento de frente con fecha de mañana: el prompt debe decir
        # que viene en camino, no que ya pasó (error 22 dic).
        import os
        from unittest.mock import patch
        eventos = [{
            "tipo": "frente_frio", "fecha": "2026-12-15",
            "severidad": 2, "titulo": "Frente frío mañana en Tempoal",
            "detalle": "La máxima cae con viento fuerte del norte.",
            "preparar": "Chamarra y asegurar cosas sueltas.",
        }]
        prompts = []

        def falso_gemini(prompt, llave, *args, **kwargs):
            prompts.append(prompt)
            return ("Viene en camino el frente frío número 14 y "
                    "mañana empieza el cambio con viento fuerte del "
                    "norte; aseguren cosas sueltas.")

        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            with patch("src.narrador.llamar_gemini", falso_gemini):
                # Hoy cálido y tranquilo, caída mañana: futura real.
                datos = datos_base(
                    tmax=(29, 29, 20, 19), tmin=(20, 20, 14, 12),
                    lluvia_mm=(0, 0, 5, 0),
                    lluvia_prob=(0, 0, 70, 0),
                    rafagas=(12, 12, 50, 30),
                    codigo=(1, 1, 61, 1))
                datos["daily"]["wind_direction_10m_dominant"] = \
                    [90, 90, 350, 0]
                texto, ia = diagnosticar_con_ia(
                    eventos, datos,
                    corroboracion={"frente_numero": 14})
        self.assertEqual(ia, "IA verificada")
        self.assertIn("viene en camino", prompts[0])
        self.assertNotIn("YA PASÓ", prompts[0])
        self.assertIn("viene en camino", texto.lower())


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


class TestRioPicoYPluvial(unittest.TestCase):
    """Pico de la ventana, semántica pluvial y superficies."""

    def setUp(self):
        self.ahora = datetime(2026, 12, 14, 10, 0, tzinfo=TZ)
        self.tranquilo = datos_base(
            tmax=(28, 28, 29, 28), tmin=(19, 19, 20, 19),
            lluvia_mm=(0, 0, 0, 0), lluvia_prob=(0, 0, 0, 0),
            rafagas=(12, 12, 12, 12), codigo=(1, 1, 1, 1))

    def rio_serie(self, caudales):
        fechas = ["2026-12-14", "2026-12-15", "2026-12-16",
                  "2026-12-17"][:len(caudales)]
        return {"daily": {"time": fechas,
                          "river_discharge": list(caudales)}}

    def test_avisa_por_el_pico_no_por_el_primer_dia(self):
        from src.vigilancia import detectar_rio
        # Hoy rebasa leve (sev1) y pasado mañana viene la avenida
        # mayor (sev3): un solo evento, ya con severidad del pico.
        ev = detectar_rio(self.rio_serie([320, 400, 700, 500]),
                          self.tranquilo, self.ahora)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["severidad"], 3)
        self.assertEqual(ev[0]["id"], "rio_crecido:2026-12-16")
        self.assertEqual(ev[0]["fecha"], "2026-12-16")
        self.assertIn("avenida mayor", ev[0]["titulo"])
        self.assertIn("pasado mañana", ev[0]["titulo"])
        self.assertIn("ya viene crecido hoy", ev[0]["detalle"])
        self.assertIn("punto más alto se espera pasado mañana",
                      ev[0]["detalle"])
        self.assertIn("700 m3/s", ev[0]["detalle_tecnico"])
        self.assertIn("2026-12-14", ev[0]["detalle_tecnico"])

    def test_pico_futuro_dice_cuando_empieza_y_cuando_es_el_pico(self):
        from src.vigilancia import detectar_rio
        ev = detectar_rio(self.rio_serie([100, 320, 700]),
                          self.tranquilo, self.ahora)
        self.assertEqual(ev[0]["severidad"], 3)
        self.assertIn("empezará a crecer mañana", ev[0]["detalle"])
        self.assertIn("punto más alto se espera pasado mañana",
                      ev[0]["detalle"])

    def test_anti_spam_no_tapa_el_pico_ni_repite(self):
        import tempfile
        from src.vigilancia import revisar_alertas
        rio = self.rio_serie([320, 400, 700, 500])
        with tempfile.TemporaryDirectory() as tmp:
            primera = revisar_alertas(
                base_dir=tmp, ahora=self.ahora, enviar=False,
                datos=self.tranquilo, datos_rio=rio)
            rio_1 = [e for e in primera if e["tipo"] == "rio_crecido"]
            self.assertEqual(len(rio_1), 1)
            self.assertEqual(rio_1[0]["severidad"], 3)
            # enviar=False es prueba: no consume el anti-spam (antes
            # lo marcaba y suprimía el aviso real siguiente). El
            # anti-spam con envío real se prueba en
            # test_publicacion.py.
            segunda = revisar_alertas(
                base_dir=tmp, ahora=self.ahora, enviar=False,
                datos=self.tranquilo, datos_rio=rio)
            self.assertEqual(
                len([e for e in segunda
                     if e["tipo"] == "rio_crecido"]), 1)
            # El JSON público de la web no lleva el dato técnico.
            import json
            from pathlib import Path
            texto = (Path(tmp) / "docs" / "data"
                     / "alerta-actual.json").read_text(encoding="utf-8")
            self.assertNotIn("detalle_tecnico", texto)
            self.assertNotIn("m3/s", texto)
            self.assertIn("rio_crecido",
                          json.loads(texto)["eventos"][0]["tipo"])

    def test_pluvial_pronosticado_no_dice_que_ya_llovio(self):
        from src.vigilancia import detectar_rio
        # precipitation_sum[1:4] con past_days=1 es hoy+mañana+pasado
        # mañana: pronóstico, no lluvia pasada.
        d = datos_base(lluvia_mm=(0, 50, 50, 50))
        ev = detectar_rio(self.rio_serie([100]), d, self.ahora)
        self.assertEqual(ev[0]["tipo"], "inundacion_pluvial")
        self.assertTrue(ev[0]["detalle"].startswith(
            "Viene mucha lluvia en pocos días"))
        self.assertNotIn("Ha llovido", ev[0]["detalle"])
        self.assertIn("pronosticada hoy+2 días 150 mm",
                      ev[0]["detalle_tecnico"])
        self.assertIn("ayer 0 mm", ev[0]["detalle_tecnico"])

    def test_pluvial_ya_cayo_entre_ayer_y_hoy(self):
        from src.vigilancia import detectar_rio
        d = datos_base(lluvia_mm=(80, 50, 0, 0))
        ev = detectar_rio(self.rio_serie([100]), d, self.ahora)
        self.assertEqual(ev[0]["tipo"], "inundacion_pluvial")
        self.assertIn("Ya llovió mucho entre ayer y hoy",
                      ev[0]["detalle"])
        self.assertIn("ayer 80 mm", ev[0]["detalle_tecnico"])

    def test_aviso_publico_sin_tecnicismos_en_todos_los_eventos(self):
        from src.vigilancia import detectar_rio
        eventos = []
        eventos += detectar_eventos(datos_base(), self.ahora)
        eventos += detectar_eventos(datos_base(
            tmax=(30, 41, 40, 30), tmin=(20, 24, 24, 20),
            lluvia_mm=(0, 0, 0, 0), lluvia_prob=(0, 0, 0, 0),
            rafagas=(10, 10, 10, 10), codigo=(1, 1, 1, 1)), self.ahora)
        eventos += detectar_eventos(datos_base(
            tmax=(28, 28, 28, 28), tmin=(19, 5, 5, 19),
            lluvia_mm=(0, 40, 0, 0), lluvia_prob=(0, 100, 0, 0),
            rafagas=(10, 10, 10, 10), codigo=(1, 95, 2, 1)),
            self.ahora,
            {"2026-12-15": {"lluvia_prob": 10, "tmax": 28}})
        eventos += detectar_rio(self.rio_serie([320, 700]),
                                self.tranquilo, self.ahora)
        texto = formatear_aviso(eventos, self.ahora)
        for prohibido in (" mm", "%", "sensación", "km/h", "m3/s",
                          "caudal", "lectura de la IA", "Índice UV"):
            self.assertNotIn(prohibido, texto)

    def test_publicar_alerta_actual_quita_detalle_tecnico(self):
        import tempfile
        from pathlib import Path
        from src.vigilancia import detectar_rio, publicar_alerta_actual
        ev = detectar_rio(self.rio_serie([700]), self.tranquilo,
                          self.ahora)
        with tempfile.TemporaryDirectory() as tmp:
            publicar_alerta_actual(ev, self.ahora, base_dir=tmp)
            texto = (Path(tmp) / "docs" / "data"
                     / "alerta-actual.json").read_text(encoding="utf-8")
        self.assertNotIn("detalle_tecnico", texto)
        self.assertNotIn("m3/s", texto)
        self.assertIn("Río Tempoal", texto)

    def test_caption_y_ejecutivo_diarios_con_rio(self):
        from src.formato import (generar_caption_panorama,
                                 generar_caption_tarjeta,
                                 generar_mensaje_completo)
        from src.vigilancia import detectar_rio
        ev = detectar_rio(self.rio_serie([320, 700]),
                          self.tranquilo, self.ahora)
        caption = generar_caption_tarjeta(
            datos_base(), narrativa_dia="x" * 900, eventos_rio=ev)
        self.assertIn("río", caption.lower())
        self.assertNotIn("m3/s", caption)
        self.assertLessEqual(len(caption), 1000)
        ejecutivo = generar_mensaje_completo(
            datos_base(), [], [], eventos_rio=ev)
        self.assertIn("RÍO TEMPOAL E INUNDACIÓN", ejecutivo)
        self.assertIn("700 m3/s", ejecutivo)
        sin_rio = generar_mensaje_completo(datos_base(), [], [])
        self.assertNotIn("RÍO TEMPOAL E INUNDACIÓN", sin_rio)
        panorama = generar_caption_panorama(None, eventos_rio=ev)
        self.assertIn("río", panorama.lower())
        self.assertNotIn("m3/s", panorama)

    def test_calor_extremo_diario_desde_38_y_golpe_desde_40(self):
        from src.alertas import analizar_riesgos_climaticos
        daily = {
            "time": ["2026-12-14", "2026-12-15"],
            "temperature_2m_max": [30, 38],
            "temperature_2m_min": [20, 22],
            "wind_direction_10m_dominant": [90, 90],
            "wind_gusts_10m_max": [10, 10],
            "precipitation_sum": [0, 0],
            "uv_index_max": [5, 5],
        }
        self.assertTrue(any("CALOR EXTREMO" in a
                            for a in analizar_riesgos_climaticos(daily)))
        daily["temperature_2m_max"] = [30, 40]
        self.assertTrue(any("golpe de calor" in a
                            for a in analizar_riesgos_climaticos(daily)))


class TestAuditoria23DicVigilancia(unittest.TestCase):
    def test_evento_manana_con_entrada_hoy_se_nombra_hoy(self):
        from src.vigilancia import ajustar_eventos_por_fase
        # daily[0]=ayer cálido, hoy entra (norte+lluvia, 27°),
        # mañana caída a 20°: fase en_curso, no futura.
        datos = datos_base(
            tmax=(30, 27, 20, 19), tmin=(18, 21, 16, 15),
            lluvia_mm=(0, 3, 1, 0), lluvia_prob=(0, 60, 20, 0),
            rafagas=(15, 55, 60, 20), codigo=(1, 61, 2, 1))
        datos["daily"]["wind_direction_10m_dominant"] = [90, 350, 0, 90]
        eventos = [{"tipo": "frente_frio", "fecha": "2026-12-15",
                    "severidad": 3,
                    "titulo": "Frente frío mañana en Tempoal",
                    "detalle": "La máxima cae de 27° a 20°.",
                    "preparar": "Chamarra gruesa."}]
        salida = ajustar_eventos_por_fase(eventos, datos)
        self.assertIn("hoy", salida[0]["titulo"])
        self.assertNotIn("mañana en Tempoal", salida[0]["titulo"])
        self.assertIn("mañana será el día más frío",
                      salida[0]["detalle"])
        # id/fecha anti-spam intactos, original sin mutar
        self.assertEqual(salida[0]["fecha"], "2026-12-15")
        self.assertIn("mañana", eventos[0]["titulo"])


class TestSmnReal23Dic(unittest.TestCase):
    """Fixture con datos reales capturados 2026-12-23 ~08:00 CST.

    Open-Meteo Tempoal: hoy máx 31.7, mañana 19.7, ráfaga hoy
    53.3 del NE (47°), sin lluvia. SMN aviso 356 del 22 dic:
    «A PARTIR DE MAÑANA MIÉRCOLES, EL FRENTE FRÍO NÚM. 14… EVENTO
    DE “NORTE” DE FUERTE A INTENSO EN EL LITORAL DEL GOLFO»,
    menciona Veracruz y Tamaulipas. En producción
    fenomenos.norte salió False por las comillas tipográficas y
    la fase quedó futura: la web de las 08:04 dijo «viene en
    camino… el cambio empieza mañana» ya entrando hoy.
    """

    TEXTO_PDF = (
        "No. Aviso: 356\n"
        "Ciudad de México a 22 de Diciembre del 2026.\n"
        "A PARTIR DE MAÑANA MIÉRCOLES, EL FRENTE FRÍO NÚM. 14 Y "
        "SU MASA DE AIRE POLAR GENERARÁN FUERTES RACHAS DE VIENTO "
        "Y MARCADO DESCENSO DE TEMPERATURA EN LA MESA DEL NORTE, "
        "LA MESA CENTRAL Y EL ORIENTE DEL PAÍS. EVENTO DE "
        "“NORTE” DE FUERTE A INTENSO EN EL LITORAL DEL GOLFO DE "
        "MÉXICO. Chubascos en Veracruz y Tamaulipas.")

    def _datos(self, rafaga_hoy=53.3):
        return {
            "daily_previos": {
                "time": ["2026-12-21", "2026-12-22"],
                "temperature_2m_max": [26.3, 28.1],
                "temperature_2m_min": [17.7, 18.7],
                "precipitation_sum": [0.8, 0.0],
                "precipitation_probability_max": [39, 0],
                "wind_gusts_10m_max": [16.2, 21.2],
                "wind_direction_10m_dominant": [8, 152]},
            "daily": {
                "time": ["2026-12-23", "2026-12-24", "2026-12-25"],
                "temperature_2m_max": [31.7, 19.7, 18.5],
                "temperature_2m_min": [19.4, 16.3, 14.5],
                "precipitation_sum": [0.0, 0.0, 0.0],
                "precipitation_probability_max": [6, 43, 4],
                "wind_gusts_10m_max": [rafaga_hoy, 31.7, 12.6],
                "wind_direction_10m_dominant": [47, 334, 283]},
            "hourly": {"time": [], "wind_gusts_10m": [],
                       "wind_direction_10m": [],
                       "precipitation_probability": []}}

    def test_parser_evento_norte_con_comillas(self):
        from src.vigilancia import _parsear_aviso_smn
        corr = _parsear_aviso_smn(self.TEXTO_PDF)
        self.assertEqual(corr["frente_numero"], 14)
        self.assertEqual(corr["numero_aviso"], "356")
        self.assertTrue(corr["menciona_veracruz"])
        self.assertTrue(corr["menciona_tamaulipas"])
        self.assertTrue(corr["fenomenos"]["norte"])
        self.assertEqual(corr["fecha_aviso_iso"], "2026-12-22")
        self.assertEqual(corr["frente_region_desde"], "2026-12-23")

    def test_fase_en_curso_datos_reales(self):
        from src.narrador import determinar_fase_frente
        from src.vigilancia import _parsear_aviso_smn
        corr = _parsear_aviso_smn(self.TEXTO_PDF)
        info = determinar_fase_frente(self._datos(), corr)
        self.assertEqual(info["fase"], "en_curso")
        self.assertTrue(info["viento_fuerte_hoy"])
        self.assertTrue(info["smn_region_hoy"])
        self.assertEqual(info["smn_desde"], "2026-12-23")

    def test_en_curso_aunque_viento_aun_no_apriete(self):
        from src.narrador import determinar_fase_frente
        from src.vigilancia import _parsear_aviso_smn
        corr = _parsear_aviso_smn(self.TEXTO_PDF)
        info = determinar_fase_frente(
            self._datos(rafaga_hoy=20.0), corr)
        self.assertFalse(info["viento_fuerte_hoy"])
        self.assertEqual(info["fase"], "en_curso")

    def test_dia_antes_sigue_futura(self):
        # El 22, con el mismo aviso, «desde mañana» aún no llega:
        # no se adelanta la fase.
        from src.narrador import determinar_fase_frente
        from src.vigilancia import _parsear_aviso_smn
        corr = _parsear_aviso_smn(self.TEXTO_PDF)
        datos = self._datos()
        datos["daily"]["time"] = ["2026-12-22", "2026-12-23",
                                  "2026-12-24"]
        datos["daily"]["temperature_2m_max"] = [28.1, 31.7, 19.7]
        info = determinar_fase_frente(datos, corr)
        self.assertFalse(info["smn_region_hoy"])
        self.assertEqual(info["fase"], "futura")
