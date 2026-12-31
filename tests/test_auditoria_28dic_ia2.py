"""Auditoría 28 dic (IA): hallazgos altos. Falla-antes/pasa-después.

1) PDF SMN no leído != aviso sin frente (aviso_leido=False).
2) Fase sin_evidencia rechaza futuro/hoy/pasado y sinónimos.
3) Caption diario armado verificado como conjunto.
4) Basura IA: HTML, markdown, preámbulos, emoji solo, corto,
   inglés evidente, finishReason truncado.
5) Tecnicismos en palabras y dominios sin esquema.
6) Grados/cielo con alcance mañana por tarde/noche y día semana.
7) Ropa extrema, UV extremo y negaciones falsas básicas.
8) Vigilancia: diagnóstico IA best-effort total, Groq 300 tokens,
   SMN no se reintenta dos veces en la misma corrida.
"""
import os
import unittest
from unittest.mock import MagicMock, patch

from src.formato import generar_caption_tarjeta
from src.narrador import (
    _extraer_texto_gemini, _extraer_texto_groq,
    construir_prompt, construir_prompt_dia, llamar_groq,
    validar_narrativa)
from src.verificacion import (
    contexto_desde_datos, fase_contradice_texto, normalizar,
    verificar_texto)
from src.vigilancia import (
    _parsear_aviso_smn, diagnosticar_con_ia, formatear_aviso,
    revisar_alertas, texto_corroboracion)


def datos(hoy_max=30.0, hoy_min=20.0, man_max=29.0, man_min=19.0,
          codigo_hoy=1, codigo_man=1, prob_hoy=0, lluvia_hoy=0.0,
          uv_hoy=5.0, rafaga_hoy=12.0, dir_hoy=90.0,
          temp_hora_hoy=None, temp_hora_man=None, nubes_hoy=10,
          nubes_man=10):
    """Hoy 2026-12-28 lunes, mañana martes, pasado miércoles."""
    fechas = ["2026-12-28", "2026-12-29", "2026-12-30"]
    horas = [f"{f}T{h:02d}:00" for f in fechas for h in range(24)]
    th = temp_hora_hoy if temp_hora_hoy is not None else [25.0] * 24
    tm = temp_hora_man if temp_hora_man is not None else [24.0] * 24
    temps = th + tm + [24.0] * 24
    return {
        "current": {"time": "2026-12-28T06:00",
                    "temperature_2m": 22.0,
                    "apparent_temperature": 22.0,
                    "weather_code": codigo_hoy},
        "hourly": {
            "time": horas,
            "temperature_2m": temps,
            "apparent_temperature": temps,
            "precipitation_probability": [prob_hoy] * 24 + [0] * 48,
            "precipitation": [0.0] * 72,
            "weather_code": [codigo_hoy] * 24 + [codigo_man] * 24
                            + [1] * 24,
            "wind_speed_10m": [8.0] * 72,
            "wind_direction_10m": [dir_hoy] * 72,
            "wind_gusts_10m": [rafaga_hoy] * 24 + [12.0] * 48,
            "surface_pressure": [1015.0] * 72,
            "cloud_cover": [nubes_hoy] * 24 + [nubes_man] * 24
                           + [10] * 24,
            "uv_index": [uv_hoy] * 72,
        },
        "daily": {
            "time": fechas,
            "temperature_2m_max": [hoy_max, man_max, 29.0],
            "temperature_2m_min": [hoy_min, man_min, 19.0],
            "apparent_temperature_max": [hoy_max, man_max, 29.0],
            "apparent_temperature_min": [hoy_min, man_min, 19.0],
            "precipitation_sum": [lluvia_hoy, 0.0, 0.0],
            "precipitation_probability_max": [prob_hoy, 0, 0],
            "weather_code": [codigo_hoy, codigo_man, 1],
            "wind_speed_10m_max": [10.0, 10.0, 10.0],
            "wind_gusts_10m_max": [rafaga_hoy, 12.0, 12.0],
            "wind_direction_10m_dominant": [dir_hoy, 90.0, 90.0],
            "uv_index_max": [uv_hoy, 5.0, 5.0],
            "sunrise": [f + "T07:00" for f in fechas],
            "sunset": [f + "T18:00" for f in fechas],
        },
        "daily_previos": {
            "time": ["2026-12-26", "2026-12-27"],
            "temperature_2m_max": [30.0, 30.0],
            "temperature_2m_min": [20.0, 20.0],
            "precipitation_sum": [0.0, 0.0],
            "precipitation_probability_max": [0, 0],
            "wind_gusts_10m_max": [12.0, 12.0],
            "wind_direction_10m_dominant": [90.0, 90.0],
            "weather_code": [1, 1],
        },
    }


def ctx(d=None, corroboracion=None, fase="sin_evidencia"):
    return contexto_desde_datos(
        datos=d or datos(), corroboracion=corroboracion,
        fase_info={"fase": fase, "residual_previo": False},
        fechas_permitidas=["2026-12-28", "2026-12-29",
                           "2026-12-30"],
        rels_default=[0])


MUNICIPAL_SOLO = {
    "fuente": "SMN (CONAGUA), pronóstico municipal",
    "numero_aviso": None, "frente_numero": None,
    "aviso_leido": False,
    "menciona_veracruz": True, "menciona_tamaulipas": False,
    "menciona_region": True, "norte_rachas": None,
    "fenomenos": {},
    "municipal": {"2026-12-28": {"tmax": 30.0, "tmin": 20.0,
                                 "prec": 0.0, "probprec": 0.0,
                                 "rafagas": 12.0,
                                 "direccion": 90.0,
                                 "desciel": "Despejado"}},
}
AVISO_SIN_FRENTE = {
    "fuente": "SMN (CONAGUA), Pronóstico Extendido a 96 h",
    "numero_aviso": "800", "frente_numero": None,
    "aviso_leido": True,
    "menciona_veracruz": True, "menciona_tamaulipas": False,
    "menciona_region": True, "norte_rachas": None,
    "fenomenos": {"norte": False, "lluvia": False},
    "municipal": {},
}


class TestAvisoNoLeido(unittest.TestCase):
    def test_parser_marca_aviso_leido(self):
        r = _parsear_aviso_smn(
            "No. Aviso: 800\nCiudad de México a 28 de diciembre "
            "del 2026\nVeracruz con ambiente caluroso.")
        self.assertTrue(r["aviso_leido"])

    def test_pdf_no_leido_no_es_aviso_sin_frente(self):
        # Con fase local futura y solo municipal (PDF caído), decir
        # «viene un frente» en palabras NO se rechaza como si el
        # aviso hubiera dicho que no hay frente.
        texto = ("Ojo: viene un frente con viento fuerte del norte "
                 "y descenso de temperatura, aseguren cosas sueltas "
                 "y tengan chamarra buena a la mano.")
        d = datos(rafaga_hoy=12.0)
        # viento fuerte mañana para respaldar la frase
        d["daily"]["wind_gusts_10m_max"][1] = 50.0
        d["daily"]["wind_direction_10m_dominant"][1] = 0.0
        c = contexto_desde_datos(
            datos=d, corroboracion=MUNICIPAL_SOLO,
            fase_info={"fase": "futura", "residual_previo": False},
            fechas_permitidas=["2026-12-28", "2026-12-29"],
            rels_default=[0, 1])
        motivos = verificar_texto(texto, c)
        self.assertFalse(any("no confirma como frente" in m
                             for m in motivos), motivos)

    def test_aviso_leido_sin_frente_si_rechaza_llamarlo_frente(self):
        texto = ("Ojo: viene un frente con viento fuerte del norte "
                 "y descenso de temperatura, aseguren cosas sueltas.")
        motivos = verificar_texto(
            texto, ctx(corroboracion=AVISO_SIN_FRENTE, fase="futura"))
        self.assertTrue(any("frente" in m for m in motivos), motivos)

    def test_no_afirmar_corroboracion_sin_aviso_leido(self):
        linea = texto_corroboracion(
            {**MUNICIPAL_SOLO, "municipal": {}}, [])
        self.assertNotIn("corroborad", linea.lower())
        self.assertNotIn("aviso del SMN", linea)

    def test_prompt_no_dice_aviso_sin_frente_si_no_se_leyo(self):
        for prompt in (construir_prompt(datos()["daily"],
                                        corroboracion=MUNICIPAL_SOLO),
                       construir_prompt_dia(
                           datos(), corroboracion=MUNICIPAL_SOLO)):
            self.assertNotIn("el aviso vigente no confirma", prompt)
            self.assertIn("no se pudo leer", prompt.lower())


class TestFaseSinEvidencia(unittest.TestCase):
    FRASES = [
        "Ojo: viene un frente frío para Tempoal, prepárense.",
        "Se aproxima un frente frío a la región, atentos.",
        "El frente frío está por entrar a Tempoal.",
        "Hoy está entrando el frente frío con viento del norte.",
        "Tras el paso del frente frío quedó ambiente fresco.",
        "El frente frío ya quedó atrás y hoy se siente fresco.",
        "Se espera la llegada de un frente frío en estos días.",
        "El frente frío entrará mañana a Tempoal.",
    ]

    def test_sin_evidencia_rechaza_todas(self):
        for frase in self.FRASES:
            with self.subTest(frase=frase):
                self.assertTrue(fase_contradice_texto(
                    normalizar(frase), "sin_evidencia",
                    exigir_mencion=False))

    def test_sin_evidencia_texto_neutro_pasa(self):
        self.assertFalse(fase_contradice_texto(
            normalizar("Hoy se siente cálido y tranquilo en "
                       "Tempoal, ideal ropa ligera."),
            "sin_evidencia", exigir_mencion=False))

    def test_negacion_no_es_afirmacion(self):
        self.assertFalse(fase_contradice_texto(
            normalizar("Hoy no viene ningún frente y el día se "
                       "siente tranquilo."),
            "sin_evidencia", exigir_mencion=False))


class TestCaptionConjunto(unittest.TestCase):
    def test_narrativa_que_contradice_viñetas_se_retira(self):
        # Datos cálidos sin lluvia; narrativa dice lluvia fuerte y
        # chamarra gruesa: el conjunto contradice, se retira la IA
        # y quedan mañana/tarde/noche.
        narrativa = ("Hoy lloverá muy fuerte todo el día con "
                     "aguacero y frío intenso, salgan con chamarra "
                     "gruesa y paraguas grande.")
        caption = generar_caption_tarjeta(
            datos(), narrativa_dia=narrativa)
        self.assertNotIn("aguacero", caption)
        for bloque in ("POR LA MAÑANA", "TARDE", "NOCHE"):
            self.assertIn(bloque, caption)

    def test_narrativa_que_cuadra_se_queda(self):
        narrativa = ("Hoy se siente cálido y tranquilo en Tempoal, "
                     "con máxima de 30° y cielo mayormente "
                     "despejado; ropa ligera y agua a la mano.")
        caption = generar_caption_tarjeta(
            datos(), narrativa_dia=narrativa)
        self.assertIn("cálido y tranquilo", caption)
        for bloque in ("POR LA MAÑANA", "TARDE", "NOCHE"):
            self.assertIn(bloque, caption)


class TestBasuraIA(unittest.TestCase):
    MALOS = [
        "<b>Hoy</b> se siente cálido y tranquilo en Tempoal.",
        "**Hoy** se siente cálido y tranquilo en Tempoal.",
        "## Pronóstico\nHoy se siente cálido y tranquilo.",
        "Claro, aquí tienes el pronóstico: hoy se siente cálido "
        "y tranquilo en Tempoal.",
        "Como modelo de lenguaje, hoy se siente cálido en Tempoal.",
        "Espero que esto te ayude: hoy se siente cálido y "
        "tranquilo en Tempoal.",
        "☀️🌤️😀",
        "Hoy cálido.",
        "Today will be warm and sunny with light wind in the "
        "morning and a clear night, expect no rain tomorrow.",
    ]

    def test_basura_se_rechaza(self):
        for texto in self.MALOS:
            with self.subTest(texto=texto[:40]):
                self.assertTrue(verificar_texto(texto, ctx()),
                                texto)
                self.assertFalse(validar_narrativa(
                    texto, ["2026-12-28"]))

    def test_texto_bueno_no_es_basura(self):
        bueno = ("Hoy se siente cálido y tranquilo en Tempoal, "
                 "con máxima de 30°; ropa ligera y agua a la mano.")
        self.assertEqual(verificar_texto(bueno, ctx()), [])

    def test_finish_reason_truncado_gemini(self):
        data = {"candidates": [{
            "finishReason": "MAX_TOKENS",
            "content": {"parts": [{"text": "Hoy se siente cál"}]}}]}
        self.assertIsNone(_extraer_texto_gemini(data))

    def test_finish_reason_truncado_groq(self):
        data = {"choices": [{
            "finish_reason": "length",
            "message": {"content": "Hoy se siente cál"}}]}
        self.assertIsNone(_extraer_texto_groq(data))

    def test_finish_reason_normal_pasa(self):
        g = {"candidates": [{
            "finishReason": "STOP",
            "content": {"parts": [{"text": "Hoy cálido y tranquilo"}]}}]}
        self.assertEqual(_extraer_texto_gemini(g),
                         "Hoy cálido y tranquilo")
        q = {"choices": [{
            "finish_reason": "stop",
            "message": {"content": "Hoy cálido y tranquilo"}}]}
        self.assertEqual(_extraer_texto_groq(q),
                         "Hoy cálido y tranquilo")


class TestTecnicismosEnPalabras(unittest.TestCase):
    MALOS = [
        "Hoy el viento soplará a 40 kilómetros por hora en Tempoal.",
        "Hoy caerán 12 milímetros de lluvia en Tempoal, paraguas.",
        "Hoy hay 80 por ciento de lluvia en Tempoal, paraguas.",
        "Hoy se siente cálido; más datos en nanarro.github.io "
        "para la gente de Tempoal.",
        "Hoy se siente cálido según la inteligencia artificial "
        "para Tempoal.",
        "Como IA te digo que hoy se siente cálido en Tempoal.",
        "El modelo GFS dice que hoy se siente cálido en Tempoal.",
        "Según ECMWF hoy se siente cálido y tranquilo en Tempoal.",
        "Open-Meteo marca hoy cálido y tranquilo en Tempoal.",
        "El modelo dice que hoy se siente cálido en Tempoal.",
    ]

    def test_tecnicismos_en_palabras_se_rechazan(self):
        for texto in self.MALOS:
            with self.subTest(texto=texto[:40]):
                self.assertTrue(verificar_texto(texto, ctx()), texto)


class TestAlcanceMananaYDiaSemana(unittest.TestCase):
    def _datos_bloques(self):
        # Hoy tarde media 30, noche 24; mañana tarde 20, noche 15.
        hoy = [22.0] * 6 + [26.0] * 6 + [30.0] * 6 + [24.0] * 6
        man = [16.0] * 6 + [18.0] * 6 + [20.0] * 6 + [15.0] * 6
        return datos(temp_hora_hoy=hoy, temp_hora_man=man,
                     man_max=21.0, man_min=14.0)

    def test_grado_manana_por_la_tarde_es_de_manana(self):
        bueno = ("Mañana por la tarde estará fresco, con unos 20°, "
                 "y conviene llevar chamarra ligera.")
        self.assertEqual(
            verificar_texto(bueno, ctx(self._datos_bloques())), [])
        malo = ("Mañana por la tarde seguirá el calor, con unos "
                "30°, ropa ligera todo el día.")
        self.assertTrue(
            verificar_texto(malo, ctx(self._datos_bloques())))

    def test_grado_tarde_del_martes(self):
        # Mañana es martes: la tarde del martes es 20°, no los 30°
        # de la tarde de hoy lunes.
        malo = ("El martes por la tarde hará calor, con unos 30°, "
                "ropa ligera y agua a la mano.")
        self.assertTrue(
            verificar_texto(malo, ctx(self._datos_bloques())))
        bueno = ("El martes por la tarde estará fresco, con unos "
                 "20°, chamarra ligera a la mano.")
        self.assertEqual(
            verificar_texto(bueno, ctx(self._datos_bloques())), [])

    def test_cielo_manana_por_la_noche(self):
        d = datos(codigo_hoy=0, nubes_hoy=0,
                  codigo_man=3, nubes_man=95)
        malo = ("Mañana por la noche el cielo estará despejado y "
                "se verán las estrellas en Tempoal.")
        self.assertTrue(verificar_texto(malo, ctx(d)))
        bueno = ("Hoy por la noche el cielo estará despejado y se "
                 "verán las estrellas en Tempoal.")
        self.assertEqual(verificar_texto(bueno, ctx(d)), [])


class TestRopaUvNegaciones(unittest.TestCase):
    def test_chamarra_gruesa_con_calor_se_rechaza(self):
        texto = ("Hoy se siente cálido en Tempoal, salgan con "
                 "chamarra gruesa y abrigo bueno todo el día.")
        self.assertTrue(verificar_texto(texto, ctx()))

    def test_manga_corta_con_frio_se_rechaza(self):
        d = datos(hoy_max=16.0, hoy_min=9.0,
                  temp_hora_hoy=[12.0] * 24)
        texto = ("Hoy se siente fresco en Tempoal, ideal manga "
                 "corta y shorts todo el día.")
        self.assertTrue(verificar_texto(texto, ctx(d)))

    def test_uv_extremo_sin_respaldo_se_rechaza(self):
        texto = ("Hoy el sol quemará mucho la piel en Tempoal, "
                 "protector solar obligatorio todo el día.")
        self.assertTrue(verificar_texto(texto, ctx(datos(uv_hoy=3.0))))
        self.assertEqual(
            verificar_texto(texto, ctx(datos(uv_hoy=9.0))), [])

    def test_sin_lluvia_falso_se_rechaza(self):
        d = datos(prob_hoy=80, lluvia_hoy=4.0, codigo_hoy=61)
        texto = ("Hoy no lloverá nada en Tempoal, día seco y "
                 "tranquilo para salir sin paraguas.")
        self.assertTrue(verificar_texto(texto, ctx(d)))

    def test_sin_niebla_falso_se_rechaza(self):
        d = datos(codigo_hoy=45)
        texto = ("Hoy amanecerá sin niebla en Tempoal, visibilidad "
                 "perfecta en la carretera temprano.")
        self.assertTrue(verificar_texto(texto, ctx(d)))

    def test_sin_tormenta_falso_se_rechaza(self):
        d = datos(codigo_hoy=95, prob_hoy=80, lluvia_hoy=8.0)
        texto = ("Hoy no habrá tormenta en Tempoal, día tranquilo "
                 "para andar en la calle sin cuidado.")
        self.assertTrue(verificar_texto(texto, ctx(d)))


def datos_vigilancia():
    d = datos()
    # vigilancia: daily[0]=ayer, [1]=hoy, [2]=mañana
    daily = {"time": ["2026-12-27", "2026-12-28", "2026-12-29"]}
    for clave, valores in d["daily"].items():
        if clave == "time":
            continue
        daily[clave] = [valores[0], valores[0], valores[1]]
    d["daily"] = daily
    return d


EVENTO = {"id": "calor:2026-12-28", "tipo": "calor",
          "fecha": "2026-12-28", "severidad": 2,
          "titulo": "Calor hoy en Tempoal",
          "detalle": "Se va a sentir mucho calor hoy.",
          "preparar": "Tomen agua y busquen sombra."}


class TestVigilanciaBestEffort(unittest.TestCase):
    def test_diagnosticar_excepcion_no_tumba(self):
        with patch("src.narrador._generar_con_compuerta",
                   side_effect=RuntimeError("boom")), \
                patch.dict(os.environ,
                           {"GEMINI_API_KEY": "x",
                            "GROQ_API_KEY": "y"}):
            self.assertEqual(
                diagnosticar_con_ia([EVENTO], datos_vigilancia(),
                                    None),
                (None, None))

    def test_verificar_excepcion_no_tumba_aviso(self):
        ctx_aviso = ctx()
        with patch("src.verificacion.verificar_texto",
                   side_effect=RuntimeError("boom")):
            texto = formatear_aviso(
                [EVENTO], diagnostico="Párrafo de IA que no debe "
                "tumbar el aviso determinista de hoy.",
                corroboracion=None, contexto=ctx_aviso)
        self.assertIn("Calor hoy en Tempoal", texto)

    def test_groq_max_tokens_300(self):
        respuesta = MagicMock()
        respuesta.json.return_value = {"choices": [{
            "finish_reason": "stop",
            "message": {"content": "Hoy cálido y tranquilo"}}]}
        respuesta.raise_for_status.return_value = None
        with patch("src.narrador.requests.post",
                   return_value=respuesta) as post:
            llamar_groq("prompt", "llave")
        self.assertEqual(post.call_args[1]["json"]["max_tokens"],
                         300)

    def test_smn_no_se_reintenta_dos_veces_misma_corrida(self):
        import tempfile
        from datetime import datetime
        from zoneinfo import ZoneInfo
        ahora = datetime(2026, 12, 28, 10, 0,
                         tzinfo=ZoneInfo("America/Monterrey"))
        with tempfile.TemporaryDirectory() as tmp, \
                patch("src.vigilancia.corroborar_con_smn",
                      return_value=None) as smn, \
                patch("src.vigilancia.detectar_eventos",
                      return_value=[dict(EVENTO)]), \
                patch("src.vigilancia.detectar_rio",
                      return_value=[]), \
                patch("src.vigilancia.diagnosticar_con_ia",
                      return_value=(None, None)), \
                patch("src.telegram_bot.enviar_mensaje_telegram",
                      return_value=True), \
                patch("src.facebook.publicar_aviso",
                      return_value=None), \
                patch("src.facebook.actualizar_presentacion",
                      return_value=None):
            revisar_alertas(base_dir=tmp, ahora=ahora, enviar=True,
                            datos=datos_vigilancia(),
                            datos_rio=None)
        self.assertEqual(smn.call_count, 1)


if __name__ == "__main__":
    unittest.main()


class TestAdversarial(unittest.TestCase):
    def test_preambulo_con_signos(self):
        self.assertTrue(verificar_texto(
            "¡Claro! Hoy se siente cálido y tranquilo en Tempoal.",
            ctx()))

    def test_ingles_mixto_evidente(self):
        self.assertTrue(verificar_texto(
            "Hoy warm and sunny en Tempoal con viento tranquilo.",
            ctx()))

    def test_entidad_html(self):
        self.assertTrue(verificar_texto(
            "&lt;b&gt;Hoy se siente cálido y tranquilo en Tempoal.",
            ctx()))

    def test_modelo_en_ejecutivo_no_es_publico(self):
        # publico=False (ejecutivo Protección Civil) sí puede
        # nombrar el modelo; en público no.
        texto = ("El modelo marca hoy cálido y tranquilo en "
                 "Tempoal, sin lluvia en el periodo.")
        self.assertEqual(
            verificar_texto(texto, ctx(), publico=False), [])
        self.assertTrue(verificar_texto(texto, ctx()))
