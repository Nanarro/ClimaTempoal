"""Compuerta de verificación: nada se publica sin comprobarse.

Datos locales antier..pasado mañana + SMN/CONAGUA (aviso, frente,
región, fenómeno y pronóstico municipal de Tempoal). Si el texto
afirma algo falso se rechaza con motivo y la IA reescribe.
"""

import gzip
import json
import os
import unittest
from unittest.mock import MagicMock, patch

from src.narrador import obtener_narrativa_dia
from src.verificacion import contexto_desde_datos, verificar_texto
from src.vigilancia import diagnosticar_con_ia


def datos_22dic(lluvia_hoy=0.0, prob_hoy=0):
    """22 dic 2026: cálido hoy, frente entra mañana, caída el 24."""
    fechas = ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25"]
    horas = [f"{f}T{h:02d}:00" for f in fechas for h in range(24)]
    return {
        "current": {"time": "2026-12-22T06:00",
                    "temperature_2m": 22.0,
                    "apparent_temperature": 22.0,
                    "relative_humidity_2m": 70, "weather_code": 1,
                    "wind_speed_10m": 5.0},
        "hourly": {
            "time": horas,
            "temperature_2m": [25.0] * len(horas),
            "apparent_temperature": [25.0] * len(horas),
            "precipitation_probability": [prob_hoy] * 24
            + [60] * 24 + [20] * 48,
            "precipitation": [0.0] * len(horas),
            "weather_code": [1] * len(horas),
            "wind_speed_10m": [8.0] * len(horas),
            "wind_direction_10m": [90.0] * 24 + [350.0] * 72,
            "wind_gusts_10m": [15.0] * 24 + [45.0] * 24
            + [55.0] * 24 + [20.0] * 24,
            "surface_pressure": [1015.0] * len(horas),
            "cloud_cover": [20] * len(horas),
            "uv_index": [5.0] * len(horas),
        },
        "daily": {
            "time": fechas,
            "temperature_2m_max": [30.0, 28.0, 19.0, 18.0],
            "temperature_2m_min": [16.0, 16.0, 12.0, 10.0],
            "apparent_temperature_max": [30.0, 28.0, 19.0, 18.0],
            "apparent_temperature_min": [16.0, 16.0, 12.0, 10.0],
            "precipitation_sum": [lluvia_hoy, 3.0, 1.0, 0.0],
            "precipitation_probability_max": [prob_hoy, 60, 20, 10],
            "weather_code": [1, 61, 2, 1],
            "wind_speed_10m_max": [10.0, 25.0, 30.0, 12.0],
            "wind_gusts_10m_max": [15.0, 45.0, 55.0, 20.0],
            "wind_direction_10m_dominant": [90.0, 350.0, 0.0, 90.0],
            "uv_index_max": [6.0] * 4,
            "sunrise": [f + "T07:00" for f in fechas],
            "sunset": [f + "T18:00" for f in fechas],
        },
        "daily_previos": {
            "time": ["2026-12-20", "2026-12-21"],
            "temperature_2m_max": [29.0, 30.0],
            "temperature_2m_min": [17.0, 16.0],
            "precipitation_sum": [0.0, 0.0],
            "precipitation_probability_max": [0, 0],
            "wind_gusts_10m_max": [15.0, 15.0],
            "wind_direction_10m_dominant": [90.0, 90.0],
            "weather_code": [1, 1],
        },
    }


SMN_CONFIRMA = {
    "frente_numero": 14, "numero_aviso": "711",
    "menciona_veracruz": True, "menciona_tamaulipas": True,
    "menciona_region": True,
    "fenomenos": {"norte": True, "frio": True, "lluvia": False},
    "municipal": {
        "2026-12-22": {"tmax": 30.8, "tmin": 16.4, "prec": 0.0,
                       "probprec": 0.0, "rafagas": 15.9,
                       "direccion": 135.0, "desciel": "Despejado"},
        "2026-12-23": {"tmax": 30.9, "tmin": 16.2, "prec": 0.0,
                       "probprec": 0.0, "rafagas": 29.2,
                       "direccion": 45.0, "desciel": "Poco nuboso"},
        "2026-12-24": {"tmax": 21.5, "tmin": 12.0, "prec": 0.1,
                       "probprec": 0.0, "rafagas": 25.3,
                       "direccion": 90.0,
                       "desciel": "Medio nublado"},
    },
}

TEXTO_BUENO = (
    "Hoy martes se siente agradable y cálido, con máxima de 30°. "
    "Ojo: viene en camino el frente frío número 14 y mañana "
    "miércoles empieza el cambio, con viento fuerte del norte "
    "hacia el jueves, con máxima de solo 19°. Aseguren cosas "
    "sueltas y tengan chamarra buena a la mano.")


def contexto(datos=None, corroboracion=SMN_CONFIRMA):
    from src.narrador import determinar_fase_frente
    datos = datos or datos_22dic()
    return contexto_desde_datos(
        datos=datos, corroboracion=corroboracion,
        fase_info=determinar_fase_frente(datos),
        fechas_permitidas=["2026-12-22", "2026-12-23",
                           "2026-12-24"],
        rels_default=[0, 1, 2])


class TestCompuerta(unittest.TestCase):
    def test_texto_correcto_pasa(self):
        self.assertEqual(verificar_texto(TEXTO_BUENO, contexto()), [])

    def test_frente_dejado_viniendo_se_rechaza(self):
        malo = ("Se siente el aire fresco que dejó el frente frío "
                "número 14 en Tempoal, día agradable.")
        motivos = verificar_texto(malo, contexto())
        self.assertTrue(any("fase" in m for m in motivos))

    def test_sin_lluvia_lloviendo_se_rechaza(self):
        datos = datos_22dic(lluvia_hoy=12.0, prob_hoy=90)
        malo = ("Hoy sin lluvia en Tempoal. Viene en camino el "
                "frente frío número 14 con viento fuerte del norte.")
        motivos = verificar_texto(malo, contexto(datos))
        self.assertTrue(any("no lloverá" in m for m in motivos))

    def test_calma_con_norte_se_rechaza(self):
        malo = ("Mañana miércoles viento tranquilo y sin norte. "
                "Viene en camino el frente frío número 14.")
        motivos = verificar_texto(malo, contexto())
        self.assertTrue(any("tranquilo" in m for m in motivos))

    def test_grado_inventado_se_rechaza(self):
        malo = TEXTO_BUENO.replace("máxima de 30°", "máxima de 8°")
        motivos = verificar_texto(malo, contexto())
        self.assertTrue(any("8°" in m for m in motivos))

    def test_dia_equivocado_se_rechaza(self):
        # El 24 de diciembre de 2026 cae jueves, no viernes.
        malo = TEXTO_BUENO + " El viernes 24 de diciembre hará frío."
        motivos = verificar_texto(malo, contexto())
        self.assertTrue(any("viernes" in m for m in motivos))

    def test_numero_frente_distinto_al_smn_se_rechaza(self):
        malo = TEXTO_BUENO.replace("número 14", "número 15")
        motivos = verificar_texto(malo, contexto())
        self.assertTrue(any("SMN" in m and "14" in m
                            for m in motivos))

    def test_smn_no_confirma_frente_se_rechaza(self):
        smn_sin_frente = dict(SMN_CONFIRMA, frente_numero=None,
                              numero_aviso="712")
        motivos = verificar_texto(
            TEXTO_BUENO, contexto(corroboracion=smn_sin_frente))
        self.assertTrue(any("SMN" in m for m in motivos))

    def test_smn_no_responde_sin_numero_pasa_con_numero_no(self):
        ctx = contexto(corroboracion=None)
        sin_numero = ("Hoy cálido con máxima de 30°. Mañana "
                      "miércoles empieza el cambio con viento "
                      "fuerte del norte hacia el jueves; aseguren "
                      "cosas sueltas y chamarra buena.")
        self.assertEqual(verificar_texto(sin_numero, ctx), [])
        motivos = verificar_texto(TEXTO_BUENO, ctx)
        self.assertTrue(any("número de frente" in m
                            for m in motivos))

    def test_nieve_sin_respaldo_se_rechaza(self):
        malo = TEXTO_BUENO + " Además caerá nieve en Tempoal."
        motivos = verificar_texto(malo, contexto())
        self.assertTrue(any("nieve" in m for m in motivos))

    def test_omision_lluvia_confirmada_smn_se_rechaza(self):
        datos = datos_22dic(lluvia_hoy=15.0, prob_hoy=95)
        smn = dict(SMN_CONFIRMA,
                   fenomenos={"lluvia": True, "norte": True})
        texto = ("Hoy cálido. Viene en camino el frente frío "
                 "número 14 con viento fuerte del norte mañana.")
        motivos = verificar_texto(texto, contexto(datos, smn))
        self.assertTrue(any("lluvia" in m for m in motivos))

    def test_tecnicismos_se_rechazan(self):
        malo = TEXTO_BUENO + " Viento de 55 km/h con 80% de lluvia."
        motivos = verificar_texto(malo, contexto())
        self.assertTrue(any("tecnicismos" in m for m in motivos))


class TestAutocorreccion(unittest.TestCase):
    def test_gemini_falla_y_corrige_con_motivo(self):
        malo = ("Se siente el aire fresco que dejó el frente frío "
                "número 14 en Tempoal.")
        prompts = []

        def falso_gemini(prompt, llave, *args, **kwargs):
            prompts.append(prompt)
            return malo if len(prompts) == 1 else TEXTO_BUENO

        with patch("src.narrador.llamar_gemini", falso_gemini):
            texto = obtener_narrativa_dia(
                datos_22dic(), api_key="k", groq_api_key="",
                corroboracion=SMN_CONFIRMA)
        self.assertEqual(texto, TEXTO_BUENO)
        self.assertIn("Motivos concretos", prompts[1])
        self.assertIn("fase", prompts[1])

    def test_ambas_fallan_sale_fallback_verificado(self):
        malo = "Hoy caerá nieve con máxima de 8° en Tempoal."
        with patch("src.narrador.llamar_gemini",
                   lambda *a, **k: malo), \
                patch("src.narrador.llamar_groq",
                      lambda *a, **k: malo):
            texto = obtener_narrativa_dia(
                datos_22dic(), api_key="k", groq_api_key="g",
                corroboracion=SMN_CONFIRMA)
        self.assertIn("viene en camino el frente frío número 14",
                      texto)
        self.assertNotIn("nieve", texto)

    def test_vigilancia_autocorrige(self):
        fechas = ["2026-12-21", "2026-12-22", "2026-12-23",
                  "2026-12-24"]
        horas = [f"{f}T{h:02d}:00" for f in fechas for h in range(24)]
        datos = {
            "hourly": {
                "time": horas, "temperature_2m": [25.0] * len(horas),
                "apparent_temperature": [25.0] * len(horas),
                "precipitation_probability": [0] * len(horas),
                "precipitation": [0.0] * len(horas),
                "weather_code": [1] * len(horas),
                "wind_speed_10m": [8.0] * len(horas),
                "wind_direction_10m": [350.0] * len(horas),
                "wind_gusts_10m": [45.0] * len(horas),
                "surface_pressure": [1015.0] * len(horas),
                "visibility": [20000] * len(horas),
                "uv_index": [5.0] * len(horas),
            },
            "daily": {
                "time": fechas,
                "temperature_2m_max": [30.0, 30.0, 28.0, 19.0],
                "temperature_2m_min": [16.0, 16.0, 16.0, 12.0],
                "apparent_temperature_max": [30.0] * 4,
                "apparent_temperature_min": [16.0] * 4,
                "precipitation_sum": [0.0, 0.0, 3.0, 1.0],
                "precipitation_probability_max": [0, 0, 60, 20],
                "weather_code": [1, 1, 61, 2],
                "wind_speed_10m_max": [10.0, 10.0, 25.0, 30.0],
                "wind_gusts_10m_max": [15.0, 15.0, 45.0, 55.0],
                "wind_direction_10m_dominant": [90.0, 90.0, 350.0, 0.0],
                "uv_index_max": [6.0] * 4,
            },
        }
        eventos = [{"tipo": "frente_frio", "fecha": "2026-12-23",
                    "severidad": 2,
                    "titulo": "Frente frío mañana en Tempoal",
                    "detalle": "Cae la temperatura con norte.",
                    "preparar": "Chamarra y asegurar cosas sueltas."}]
        respuestas = iter([
            "Ya pasó el frente frío número 14 y dejó aire frío.",
            "Viene en camino el frente frío número 14 y mañana "
            "empieza el cambio con viento fuerte del norte; "
            "aseguren cosas sueltas y chamarra buena."])
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), \
                patch("src.narrador.llamar_gemini",
                      lambda *a, **k: next(respuestas)):
            texto, ia = diagnosticar_con_ia(
                eventos, datos, corroboracion=SMN_CONFIRMA)
        self.assertIn("viene en camino", texto.lower())
        self.assertEqual(ia, "IA verificada")


class TestSmnMunicipal(unittest.TestCase):
    def test_filtra_tempoal_30_161_y_cachea(self):
        from src import vigilancia
        registros = [
            {"ides": "30", "idmun": "161", "nmun": "Tempoal",
             "dloc": "20261222T00", "tmax": "30.8", "tmin": "16.4",
             "prec": "0.0", "probprec": "0", "raf": "15.9",
             "velvien": "5.3", "dirvieng": "135.0",
             "desciel": "Despejado"},
            {"ides": "20", "idmun": "54", "nmun": "Otro",
             "dloc": "20261222T00", "tmax": "24.0", "tmin": "7.0",
             "prec": "0.0", "probprec": "0", "raf": "10.0",
             "velvien": "5.0", "dirvieng": "90.0",
             "desciel": "Despejado"},
        ]
        respuesta = MagicMock()
        respuesta.content = gzip.compress(
            json.dumps(registros).encode("utf-8"))
        respuesta.raise_for_status.return_value = None
        vigilancia._SMN_MUNICIPAL_CACHE.update(cuando=None,
                                               datos=None)
        with patch("src.vigilancia.requests.get",
                   return_value=respuesta) as mock_get, \
                patch("os.path.exists", return_value=False):
            datos = vigilancia.obtener_pronostico_smn_tempoal()
            otra = vigilancia.obtener_pronostico_smn_tempoal()
        self.assertEqual(list(datos), ["2026-12-22"])
        self.assertEqual(datos["2026-12-22"]["tmax"], 30.8)
        self.assertEqual(otra, datos)
        mock_get.assert_called_once()


if __name__ == "__main__":
    unittest.main()


class TestAuditoria23Dic(unittest.TestCase):
    """Casos exactos auditoría 23 dic 2026."""
    def _ctx(self, fase):
        datos = datos_22dic()
        return contexto_desde_datos(
            datos=datos,
            corroboracion={"frente_numero": 14,
                           "menciona_veracruz": True,
                           "fenomenos": {"norte": True}},
            fase_info={"fase": fase}, rels_default=[0, 1])

    def test_frente_manana_rechazado_en_curso(self):
        malo = ("Frente frío mañana en Tempoal, el cambio drástico "
                "empieza mañana con viento fuerte del norte.")
        self.assertTrue(verificar_texto(malo, self._ctx("en_curso")))

    def test_manana_mas_frio_permitido_en_curso(self):
        bueno = ("El frente frío número 14 está entrando hoy con "
                 "viento fuerte del norte; mañana será el día más "
                 "frío, aseguren cosas sueltas.")
        self.assertEqual(verificar_texto(bueno, self._ctx("en_curso")),
                         [])

    def test_palabra_partida_y_haras_rechazados(self):
        malo = "¡At/ención en Tempoal! Harás caluroso por la mañana."
        motivos = verificar_texto(malo, self._ctx("en_curso"))
        self.assertTrue(any("partida" in m for m in motivos))
        self.assertTrue(any("harás" in m for m in motivos))

    def test_probabilidad_de_lluvia_rechazada(self):
        malo = "No hay probabilidad de lluvia hoy en Tempoal."
        self.assertTrue(verificar_texto(malo, self._ctx("en_curso")))
