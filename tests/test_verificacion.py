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
                "wind_direction_10m": [90.0] * 48 + [350.0] * 48,
                "wind_gusts_10m": [15.0] * 48 + [45.0] * 24
                + [55.0] * 24,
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


def datos_23dic_web():
    """23 dic 2026 web: frente entrando hoy, tarde bloque 27°.

    Hoy cálido al mediodía (máxima diaria 31°) pero el bloque
    tarde que muestra la tarjeta/web promedia 27° y la noche 21°
    con llovizna; mañana jueves máxima 20°. Viento fuerte hoy
    del noreste (no norte franco) y lluvia solo llovizna: la
    señal local sola decía futura.
    """
    fechas = ["2026-12-23", "2026-12-24", "2026-12-25"]
    horas = [f"{f}T{h:02d}:00" for f in fechas for h in range(24)]
    temps_hoy = ([20.0] * 6
                 + [20.0, 21.0, 22.0, 24.0, 26.0, 28.0]
                 + [31.0, 30.0, 28.0, 27.0, 25.0, 21.0]
                 + [21.0] * 6)
    return {
        "current": {"time": "2026-12-23T07:51",
                    "temperature_2m": 21.0,
                    "apparent_temperature": 21.0,
                    "relative_humidity_2m": 80, "weather_code": 45,
                    "wind_speed_10m": 20.0},
        "hourly": {
            "time": horas,
            "temperature_2m": temps_hoy + [18.0] * 48,
            "apparent_temperature": temps_hoy + [18.0] * 48,
            "precipitation_probability": [40] * 24 + [20] * 48,
            "precipitation": [0.1] * 24 + [0.0] * 48,
            "weather_code": [51] * 24 + [2] * 48,
            "wind_speed_10m": [25.0] * 24 + [15.0] * 48,
            "wind_direction_10m": [60.0] * 24 + [350.0] * 48,
            "wind_gusts_10m": [55.0] * 24 + [40.0] * 48,
            "surface_pressure": [1012.0] * len(horas),
            "cloud_cover": [60] * len(horas),
            "uv_index": [4.0] * len(horas),
        },
        "daily": {
            "time": fechas,
            "temperature_2m_max": [31.0, 20.0, 19.0],
            "temperature_2m_min": [16.0, 15.0, 12.0],
            "apparent_temperature_max": [31.0, 20.0, 19.0],
            "apparent_temperature_min": [16.0, 15.0, 12.0],
            "precipitation_sum": [1.0, 0.5, 0.0],
            "precipitation_probability_max": [40, 30, 10],
            "weather_code": [51, 2, 1],
            "wind_speed_10m_max": [30.0, 25.0, 15.0],
            "wind_gusts_10m_max": [55.0, 50.0, 30.0],
            "wind_direction_10m_dominant": [60.0, 350.0, 350.0],
            "uv_index_max": [5.0] * 3,
            "sunrise": [f + "T07:00" for f in fechas],
            "sunset": [f + "T18:00" for f in fechas],
        },
        "daily_previos": {
            "time": ["2026-12-21", "2026-12-22"],
            "temperature_2m_max": [30.0, 30.0],
            "temperature_2m_min": [16.0, 16.0],
            "precipitation_sum": [0.0, 0.0],
            "precipitation_probability_max": [0, 0],
            "wind_gusts_10m_max": [15.0, 15.0],
            "wind_direction_10m_dominant": [90.0, 90.0],
            "weather_code": [1, 1],
        },
    }


SMN_23DIC = {
    "frente_numero": 14, "numero_aviso": "712",
    "menciona_veracruz": True, "menciona_tamaulipas": True,
    "menciona_region": True,
    "fenomenos": {"norte": True, "frio": True, "lluvia": True},
    "municipal": {
        "2026-12-23": {"tmax": 31.0, "tmin": 16.0, "prec": 1.0,
                       "probprec": 40.0, "rafagas": 55.0,
                       "direccion": 60.0, "desciel": "Nublado"},
        "2026-12-24": {"tmax": 20.0, "tmin": 15.0, "prec": 0.5,
                       "probprec": 30.0, "rafagas": 50.0,
                       "direccion": 350.0, "desciel": "Nublado"},
    },
}

TEXTO_WEB_MALO_23 = (
    "Viene en camino el frente frío número 14 y el cambio se "
    "empieza a sentir desde mañana jueves, con máxima de 31° "
    "por la tarde. Aseguren cosas sueltas y chamarra buena.")
TEXTO_WEB_BUENO_23 = (
    "El frente frío número 14 está entrando hoy miércoles con "
    "viento fuerte del norte; aseguren cosas sueltas. Por la "
    "tarde estará cálido con 27° y por la noche refrescará a "
    "21° con posible llovizna. Mañana jueves será el día más "
    "frío, con máxima de 20°, chamarra buena.")


class TestWeb23Dic(unittest.TestCase):
    """Web regenerada 07:51 del 23 dic: fase y grado de bloque."""

    def _ctx(self, fase_info=None):
        from src.narrador import determinar_fase_frente
        datos = datos_23dic_web()
        return contexto_desde_datos(
            datos=datos, corroboracion=SMN_23DIC,
            fase_info=fase_info or determinar_fase_frente(
                datos, SMN_23DIC),
            fechas_permitidas=["2026-12-23", "2026-12-24",
                               "2026-12-25"],
            rels_default=[0, 1])

    def test_fase_en_curso_con_smn_y_viento_hoy(self):
        from src.narrador import determinar_fase_frente
        datos = datos_23dic_web()
        # Sin SMN la señal local sola lo dejaba en futura: esa
        # era la causa. Con SMN región+norte y viento fuerte hoy
        # en Tempoal, entra hoy aunque la caída sea mañana.
        self.assertEqual(
            determinar_fase_frente(datos)["fase"], "futura")
        info = determinar_fase_frente(datos, SMN_23DIC)
        self.assertEqual(info["fase"], "en_curso")
        self.assertTrue(info["viento_fuerte_hoy"])
        self.assertTrue(info["smn_region_hoy"])

    def test_contexto_sube_fase_aunque_caller_olvide_smn(self):
        ctx = self._ctx(fase_info={"fase": "futura"})
        self.assertEqual(ctx["fase"], "en_curso")

    def test_texto_web_malo_rechazado_fase_y_bloque(self):
        motivos = verificar_texto(TEXTO_WEB_MALO_23, self._ctx())
        self.assertTrue(any("fase" in m for m in motivos), motivos)
        self.assertTrue(any("bloque tarde" in m and "27°" in m
                            for m in motivos), motivos)

    def test_desde_manana_rechazado_en_curso(self):
        malo = ("El frente frío número 14 y el cambio se empieza "
                "a sentir desde mañana jueves, con viento fuerte "
                "del norte; aseguren cosas sueltas.")
        motivos = verificar_texto(malo, self._ctx())
        self.assertTrue(any("fase" in m for m in motivos), motivos)

    def test_texto_web_bueno_pasa(self):
        self.assertEqual(
            verificar_texto(TEXTO_WEB_BUENO_23, self._ctx()), [])

    def test_grado_bloque_no_es_maxima_diaria(self):
        # 31° sí es la máxima diaria/SMN de hoy, pero no el grado
        # del bloque tarde mostrado (27°): con alcance de bloque
        # se rechaza; sin bloque, como máxima de hoy, pasa.
        malo = ("El frente frío número 14 está entrando hoy con "
                "viento fuerte del norte y máxima de 31° por la "
                "tarde; aseguren cosas sueltas.")
        self.assertTrue(any("bloque tarde" in m for m in
                            verificar_texto(malo, self._ctx())))
        bueno = ("El frente frío número 14 está entrando hoy con "
                 "viento fuerte del norte; la máxima de hoy es "
                 "31° y por la noche refrescará a 21°, aseguren "
                 "cosas sueltas y chamarra.")
        self.assertEqual(verificar_texto(bueno, self._ctx()), [])

    def test_prompt_dice_entrando_hoy_y_grado_bloque(self):
        from src.narrador import construir_prompt_dia
        prompt = construir_prompt_dia(
            datos_23dic_web(), corroboracion=SMN_23DIC)
        self.assertIn("está entrando HOY", prompt)
        self.assertNotIn("viene en camino hacia Tempoal", prompt)
        self.assertIn("grado que muestra la tarjeta/web en este "
                      "bloque: 27°", prompt)

    def test_narrativa_web_autocorrige(self):
        respuestas = iter([TEXTO_WEB_MALO_23, TEXTO_WEB_BUENO_23])
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), \
                patch("src.narrador.llamar_gemini",
                      lambda *a, **k: next(respuestas)):
            texto = obtener_narrativa_dia(
                datos_23dic_web(), api_key="k", groq_api_key="",
                corroboracion=SMN_23DIC)
        self.assertEqual(texto, TEXTO_WEB_BUENO_23)

    def test_vigilancia_titulo_hoy_con_smn(self):
        from src.vigilancia import ajustar_eventos_por_fase
        datos = datos_23dic_web()
        # En vigilancia daily[0]=ayer, daily[1]=hoy.
        daily = datos["daily"]
        datos_vig = dict(datos)
        datos_vig["daily"] = {
            k: ([None] + list(v) if isinstance(v, list) else v)
            for k, v in daily.items()}
        datos_vig["daily"]["time"] = ["2026-12-22"] + daily["time"]
        datos_vig["daily_previos"] = {
            k: list(v) for k, v in datos["daily_previos"].items()}
        eventos = [{"tipo": "frente_frio", "fecha": "2026-12-24",
                    "severidad": 2,
                    "titulo": "Frente frío mañana en Tempoal",
                    "detalle": "Cae la temperatura.",
                    "preparar": "Chamarra."}]
        salida = ajustar_eventos_por_fase(
            eventos, datos_vig, SMN_23DIC)
        self.assertEqual(salida[0]["titulo"],
                         "Frente frío hoy en Tempoal")


class TestCieloYContradicciones28Dic(unittest.TestCase):
    """28 dic 2026: despejado con código 3; 26/27: contradicciones."""

    def _ctx_nublado_calmo(self):
        datos = datos_22dic()
        datos['daily']['weather_code'] = [3, 3, 3, 3]
        datos['hourly']['weather_code'] = [3] * len(
            datos['hourly']['time'])
        datos['hourly']['cloud_cover'] = [90] * len(
            datos['hourly']['time'])
        datos['daily']['wind_gusts_10m_max'] = [20.0] * 4
        datos['hourly']['wind_gusts_10m'] = [20.0] * len(
            datos['hourly']['time'])
        return contexto(datos=datos)

    def test_despejado_con_codigo_nublado_se_rechaza(self):
        malo = ("Hoy el ambiente templado nos regalará unos "
                "agradables 22° por la tarde bajo un cielo "
                "completamente despejado y un viento tranquilo.")
        motivos = verificar_texto(malo, self._ctx_nublado_calmo())
        self.assertTrue(any('nublado' in m for m in motivos),
                        motivos)

    def test_nublado_correcto_pasa(self):
        bueno = ("Hoy estará nublado, con viento tranquilo y "
                 "sin lluvia en Tempoal; viene en camino el "
                 "frente frío número 14.")
        self.assertEqual(
            verificar_texto(bueno, self._ctx_nublado_calmo()), [])

    def test_contradiccion_ropa_se_rechaza(self):
        malo = ("Frío fuerte mañana en Tempoal. Chamarra gruesa, "
                "sobre todo temprano. Vístanse con chaqueta "
                "ligera para salir.")
        motivos = verificar_texto(malo, self._ctx_nublado_calmo())
        self.assertTrue(any('ropa' in m for m in motivos), motivos)

    def test_ropa_con_contraste_de_hora_pasa(self):
        bueno = ("Temprano chamarra gruesa y conforme avance el "
                 "día, por la tarde, chaqueta ligera; viene en "
                 "camino el frente frío número 14.")
        motivos = verificar_texto(bueno, self._ctx_nublado_calmo())
        self.assertFalse(any('ropa' in m for m in motivos), motivos)

    def test_viento_fuerte_sin_respaldo_local_se_rechaza(self):
        # Aunque el SMN confirme norte regional, en Tempoal el
        # viento local es tranquilo: no se anuncia viento fuerte.
        malo = "El viento soplará fuerte mañana en Tempoal."
        motivos = verificar_texto(malo, self._ctx_nublado_calmo())
        self.assertTrue(any('viento fuerte' in m for m in motivos),
                        motivos)

    def test_contradiccion_viento_se_rechaza(self):
        malo = ("Viento fuerte del norte hoy, con viento "
                "tranquilo en Tempoal.")
        motivos = verificar_texto(malo, self._ctx_nublado_calmo())
        self.assertTrue(any('contradice' in m for m in motivos),
                        motivos)

    def test_porcentaje_en_bloque_se_rechaza(self):
        malo = ("Por la mañana: alguna llovizna de vez en "
                "cuando (30%).")
        motivos = verificar_texto(malo, self._ctx_nublado_calmo())
        self.assertTrue(motivos)
