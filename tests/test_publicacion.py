"""Auditoría 28 dic 2026: publicación, anti-duplicados y secretos.

Todo con mocks: nada sale a Telegram/Facebook/Gemini/Groq.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import requests

from src import facebook, narrador, telegram_bot, vigilancia
from src.utils import redactar_secretos
from test_vigilancia import datos_base

TZ = ZoneInfo("America/Mexico_City")
AHORA = datetime(2026, 12, 14, 10, 0, tzinfo=TZ)
TOKEN_TG = "123456:SECRETO-telegram-abcdefghijklmnopqrstuv"
ENV_TG = {"TELEGRAM_TOKEN": TOKEN_TG, "TELEGRAM_CHAT_ID": "-1001"}
ENV_FB = {"FB_PAGE_ID": "123", "FB_PAGE_TOKEN": "secreto-fb"}


class Resp:
    def __init__(self, status_code=200, payload=None, ilegible=False):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = ""
        self._ilegible = ilegible

    def json(self):
        if self._ilegible:
            raise ValueError("no es json")
        return self._payload


class TestRedaccion(unittest.TestCase):
    def test_redacta_todos_los_formatos(self):
        texto = (f"url /bot{TOKEN_TG}/sendMessage "
                 "https://x/generateContent?key=LLAVE-GEMINI "
                 "access_token=SECRETO-FB Authorization: Bearer GROQ-1")
        seguro = redactar_secretos(texto, "SECRETO-FB")
        for secreto in (TOKEN_TG, "LLAVE-GEMINI", "SECRETO-FB", "GROQ-1"):
            self.assertNotIn(secreto, seguro)


class TestTelegram(unittest.TestCase):
    def test_200_ilegible_no_reintenta(self):
        # Ya se entregó: reintentar duplicaba el mensaje 3 veces.
        with mock.patch.dict(os.environ, ENV_TG), \
                mock.patch("src.telegram_bot.requests.post",
                           return_value=Resp(200, ilegible=True)) as post:
            self.assertTrue(telegram_bot.enviar_mensaje_telegram("hola"))
            self.assertEqual(post.call_count, 1)

    def test_200_sin_message_id_no_reintenta(self):
        with mock.patch.dict(os.environ, ENV_TG), \
                mock.patch("src.telegram_bot.requests.post",
                           return_value=Resp(200, {"ok": True})) as post:
            self.assertTrue(telegram_bot.enviar_mensaje_telegram("hola"))
            self.assertEqual(post.call_count, 1)

    def test_timeout_lectura_no_reintenta(self):
        # Pudo haberse entregado (16 nov): no duplicar a ciegas.
        with mock.patch.dict(os.environ, ENV_TG), \
                mock.patch("src.telegram_bot.requests.post",
                           side_effect=requests.ReadTimeout("t")) as post:
            self.assertFalse(telegram_bot.enviar_mensaje_telegram("hola"))
            self.assertEqual(post.call_count, 1)

    def test_timeout_conexion_si_reintenta(self):
        with mock.patch.dict(os.environ, ENV_TG), \
                mock.patch("time.sleep", lambda *_: None), \
                mock.patch("src.telegram_bot.requests.post",
                           side_effect=[requests.ConnectTimeout("t"),
                                        Resp(200, {"ok": True, "result":
                                                   {"message_id": 1}})]
                           ) as post:
            self.assertTrue(telegram_bot.enviar_mensaje_telegram("hola"))
            self.assertEqual(post.call_count, 2)

    def test_429_respeta_retry_after(self):
        esperas = []
        with mock.patch.dict(os.environ, ENV_TG), \
                mock.patch("time.sleep", esperas.append), \
                mock.patch("src.telegram_bot.requests.post",
                           side_effect=[
                               Resp(429, {"parameters":
                                          {"retry_after": 17}}),
                               Resp(200, {"ok": True, "result":
                                          {"message_id": 1}})]):
            self.assertTrue(telegram_bot.enviar_mensaje_telegram("hola"))
            self.assertEqual(esperas, [17])

    def test_token_no_va_al_log(self):
        error = requests.ConnectionError(
            "Max retries exceeded with url: "
            f"/bot{TOKEN_TG}/sendMessage")
        with mock.patch.dict(os.environ, ENV_TG), \
                mock.patch("src.telegram_bot.requests.post",
                           side_effect=error):
            with self.assertLogs("src.utils", level="ERROR") as logs:
                telegram_bot.enviar_mensaje_telegram("hola",
                                                     max_reintentos=1)
            self.assertNotIn(TOKEN_TG, "\n".join(logs.output))


class TestFacebookEstado(unittest.TestCase):
    def _base_con_estado(self, base, contenido):
        ruta = Path(base) / "docs" / "data" / "facebook-estado.json"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(contenido, encoding="utf-8")
        return ruta

    def test_estado_corrupto_no_publica_ni_se_sobrescribe(self):
        for contenido in ("{corrupto", '["tarjeta:2026-12-28"]'):
            with tempfile.TemporaryDirectory() as base, \
                    tempfile.NamedTemporaryFile(suffix=".png") as img, \
                    mock.patch.dict(os.environ, ENV_FB), \
                    mock.patch("src.facebook.requests.post") as post:
                ruta = self._base_con_estado(base, contenido)
                self.assertFalse(facebook.publicar_tarjeta_diaria(
                    img.name, "cap", "2026-12-28", base_dir=base))
                self.assertFalse(facebook.publicar_aviso(
                    "aviso", clave="aviso:x:2026-12-28", base_dir=base))
                post.assert_not_called()
                self.assertEqual(ruta.read_text(encoding="utf-8"),
                                 contenido)

    def test_registrar_con_corrupto_no_borra_historial(self):
        with tempfile.TemporaryDirectory() as base:
            ruta = self._base_con_estado(base, "{corrupto")
            with self.assertRaises(OSError):
                facebook.registrar_publicado("tarjeta:2026-12-28", "cap",
                                             base_dir=base)
            self.assertEqual(ruta.read_text(encoding="utf-8"), "{corrupto")

    def test_200_ilegible_registra_y_no_republica(self):
        with tempfile.TemporaryDirectory() as base, \
                tempfile.NamedTemporaryFile(suffix=".png") as img, \
                mock.patch.dict(os.environ, ENV_FB), \
                mock.patch("src.facebook.requests.post",
                           return_value=Resp(200, ilegible=True)) as post:
            self.assertTrue(facebook.publicar_tarjeta_diaria(
                img.name, "cap", "2026-12-28", base_dir=base))
            self.assertFalse(facebook.publicar_tarjeta_diaria(
                img.name, "cap", "2026-12-28", base_dir=base))
            self.assertEqual(post.call_count, 1)
            estado = json.loads(
                (Path(base) / "docs" / "data"
                 / "facebook-estado.json").read_text(encoding="utf-8"))
            self.assertIn("huella", estado["tarjeta:2026-12-28"])
            self.assertIsNone(estado["tarjeta:2026-12-28"]["post_id"])
            # Sin temporales de la escritura atómica.
            self.assertEqual(
                list((Path(base) / "docs" / "data").glob("*.tmp")), [])

    def test_transitorio_reintenta_y_rebobina_foto(self):
        leido = []

        def post(url, data=None, files=None, timeout=None):
            leido.append(files["source"].read())
            if len(leido) == 1:
                return Resp(503, {"error": {"message": "luego"}})
            return Resp(200, {"post_id": "123_9"})

        with tempfile.TemporaryDirectory() as base, \
                mock.patch.dict(os.environ, ENV_FB), \
                mock.patch("src.facebook.time.sleep", lambda *_: None), \
                mock.patch("src.facebook.requests.post",
                           side_effect=post) as mock_post:
            img = Path(base) / "x.png"
            img.write_bytes(b"foto")
            self.assertEqual(facebook.publicar_tarjeta_diaria(
                str(img), "cap", "2026-12-28", base_dir=base), "123_9")
            self.assertEqual(mock_post.call_count, 2)
            self.assertEqual(leido, [b"foto", b"foto"])

    def test_timeout_lectura_no_reintenta_en_la_corrida(self):
        with tempfile.TemporaryDirectory() as base, \
                tempfile.NamedTemporaryFile(suffix=".png") as img, \
                mock.patch.dict(os.environ, ENV_FB), \
                mock.patch("src.facebook.requests.post",
                           side_effect=requests.ReadTimeout("t")) as post:
            self.assertFalse(facebook.publicar_tarjeta_diaria(
                img.name, "cap", "2026-12-28", base_dir=base))
            self.assertEqual(post.call_count, 1)


class TestVigilanciaPublicacion(unittest.TestCase):
    def test_cargar_estado_corrupto(self):
        for contenido in ("{corrupto", '["x"]',
                          '{"avisados": ["frio:2026-12-28"],'
                          ' "snapshot": {}}',
                          '{"avisados": {}, "snapshot": []}'):
            with tempfile.TemporaryDirectory() as base:
                ruta = (Path(base) / "docs" / "data"
                        / "alertas-estado.json")
                ruta.parent.mkdir(parents=True)
                ruta.write_text(contenido, encoding="utf-8")
                self.assertIsNone(vigilancia.cargar_estado(base))

    def test_estado_corrupto_no_envia_y_falla_visible(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("src.telegram_bot.enviar_mensaje_telegram"
                           ) as enviar:
            ruta = (Path(base) / "docs" / "data"
                    / "alertas-estado.json")
            ruta.parent.mkdir(parents=True)
            ruta.write_text("{corrupto", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                vigilancia.revisar_alertas(
                    base_dir=base, ahora=AHORA, enviar=True,
                    datos=datos_base(), datos_rio=None,
                    corroboracion={})
            enviar.assert_not_called()
            self.assertEqual(ruta.read_text(encoding="utf-8"),
                             "{corrupto")
            # La web sí refleja los eventos detectados.
            self.assertTrue((Path(base) / "docs" / "data"
                             / "alerta-actual.json").exists())

    def test_sin_datos_falla_visible(self):
        with mock.patch("src.vigilancia.obtener_datos_alerta",
                        return_value=None):
            with self.assertRaises(RuntimeError):
                vigilancia.revisar_alertas(enviar=True, datos=None)

    def test_prueba_sin_enviar_no_consume_antispam(self):
        with tempfile.TemporaryDirectory() as base:
            primera = vigilancia.revisar_alertas(
                base_dir=base, ahora=AHORA, enviar=False,
                datos=datos_base(), datos_rio=None, corroboracion={})
            segunda = vigilancia.revisar_alertas(
                base_dir=base, ahora=AHORA, enviar=False,
                datos=datos_base(), datos_rio=None, corroboracion={})
            self.assertTrue(primera)
            self.assertEqual([e["id"] for e in primera],
                             [e["id"] for e in segunda])
            self.assertFalse((Path(base) / "docs" / "data"
                              / "alertas-estado.json").exists())

    def test_antispam_con_envio_real(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("src.telegram_bot.enviar_mensaje_telegram",
                           return_value=True) as enviar:
            primera = vigilancia.revisar_alertas(
                base_dir=base, ahora=AHORA, enviar=True,
                datos=datos_base(), datos_rio=None, corroboracion={})
            segunda = vigilancia.revisar_alertas(
                base_dir=base, ahora=AHORA, enviar=True,
                datos=datos_base(), datos_rio=None, corroboracion={})
            self.assertTrue(primera)
            self.assertEqual(segunda, [])
            self.assertEqual(enviar.call_count, 1)

    def test_fallo_telegram_visible_y_reintentable(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("src.telegram_bot.enviar_mensaje_telegram",
                           side_effect=[False, True]) as enviar:
            with self.assertRaises(RuntimeError):
                vigilancia.revisar_alertas(
                    base_dir=base, ahora=AHORA, enviar=True,
                    datos=datos_base(), datos_rio=None,
                    corroboracion={})
            # Anti-spam sin marcar: la siguiente revisión reintenta.
            enviados = vigilancia.revisar_alertas(
                base_dir=base, ahora=AHORA, enviar=True,
                datos=datos_base(), datos_rio=None, corroboracion={})
            self.assertTrue(enviados)
            self.assertEqual(enviar.call_count, 2)


class TestIA(unittest.TestCase):
    def test_groq_reintenta_transitorio(self):
        ok = Resp(200, {"choices": [{"message": {"content": "Hola."}}]})
        error = Resp(503, {"error": {"message": "saturado"}})
        error.raise_for_status = lambda: (_ for _ in ()).throw(
            requests.HTTPError(response=error))
        ok.raise_for_status = lambda: None
        with mock.patch("src.narrador.time.sleep", lambda *_: None), \
                mock.patch("src.narrador.requests.post",
                           side_effect=[error, ok]) as post:
            self.assertEqual(narrador.llamar_groq("p", "llave"), "Hola.")
            self.assertEqual(post.call_count, 2)

    def test_llave_gemini_no_va_al_log(self):
        error = requests.ConnectionError(
            "Max retries exceeded with url: "
            "/v1beta/models/x:generateContent?key=LLAVE-SECRETA")
        with mock.patch("src.narrador.requests.post",
                        side_effect=error):
            with self.assertLogs("src.utils", level="WARNING") as logs:
                narrador._llamar_modelo("p", "LLAVE-SECRETA", "m",
                                        "Gemini", 1)
            self.assertNotIn("LLAVE-SECRETA", "\n".join(logs.output))

    def test_compuerta_no_llama_groq_dos_veces(self):
        with mock.patch("src.narrador.llamar_gemini",
                        return_value=None) as gemini, \
                mock.patch("src.narrador.llamar_groq",
                           return_value="Texto bueno.") as groq:
            texto = narrador._generar_con_compuerta(
                "prompt", "llave-gemini", "llave-groq", "Prueba",
                lambda t: [])
            self.assertEqual(texto, "Texto bueno.")
            self.assertEqual(groq.call_count, 1)
            # La etapa Gemini no lleva respaldo interno (ya venía
            # así): Groq solo entra por su etapa de la compuerta.
            self.assertFalse(gemini.call_args.kwargs.get("groq_api_key"))


class TestWorkflows(unittest.TestCase):
    def _leer(self, nombre):
        return (Path(__file__).resolve().parent.parent
                / ".github" / "workflows" / nombre).read_text(
                    encoding="utf-8")

    def test_main_y_alertas_comparten_concurrency(self):
        for nombre in ("main.yml", "alertas.yml"):
            self.assertIn("group: climatempoal-publicacion",
                          self._leer(nombre))

    def test_tests_bloquean_publicacion(self):
        self.assertNotIn("continue-on-error: true",
                         self._leer("main.yml"))

    def test_interpretacion_tiene_respaldo_groq(self):
        self.assertIn("GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}",
                      self._leer("interpretacion-web.yml"))

    def test_estado_se_guarda_aunque_falle(self):
        self.assertIn("if: always()", self._leer("alertas.yml"))
        # Guardado reintentable con fusión de estado (30 dic):
        # reintentar el mismo rebase no basta si el JSON chocó.
        self.assertIn("sh scripts/guardar_en_repo.sh",
                      self._leer("alertas.yml"))
        self.assertIn("sh scripts/guardar_en_repo.sh",
                      self._leer("main.yml"))
        self.assertIn("sh scripts/guardar_en_repo.sh",
                      self._leer("interpretacion-web.yml"))


if __name__ == "__main__":
    unittest.main()
