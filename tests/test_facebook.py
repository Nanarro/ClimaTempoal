import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import facebook


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = ""

    def json(self):
        return self._payload


ENV = {"FB_PAGE_ID": "123", "FB_PAGE_TOKEN": "token-de-prueba"}


class TestFacebook(unittest.TestCase):
    def test_sin_secretos_no_publica_ni_llama_api(self):
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("src.facebook.requests.post") as post:
            self.assertFalse(facebook.configurado())
            self.assertFalse(facebook.publicar_texto("Hola Tempoal"))
            self.assertFalse(facebook.publicar_foto("x.png", "Hola"))
            post.assert_not_called()

    def test_texto_plano_quita_html_telegram(self):
        self.assertEqual(
            facebook.texto_plano("⚠️ <b>AVISO</b>\n\nLluvia &amp; norte"),
            "⚠️ AVISO\n\nLluvia & norte")

    def test_publicar_foto_ok(self):
        with tempfile.NamedTemporaryFile(suffix=".png") as img, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post",
                           return_value=FakeResponse(
                               200, {"post_id": "123_456"})) as post:
            self.assertTrue(facebook.publicar_foto(img.name, "<b>Hola</b>"))
            url = post.call_args[0][0]
            self.assertIn("/123/photos", url)
            self.assertEqual(post.call_args[1]["data"]["caption"], "Hola")
            self.assertIn("source", post.call_args[1]["files"])

    def test_publicar_texto_ok(self):
        with mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post",
                           return_value=FakeResponse(200, {"id": "123_7"})):
            self.assertTrue(facebook.publicar_texto("Aviso de lluvia"))

    def test_fallo_api_no_rompe(self):
        with mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post",
                           return_value=FakeResponse(
                               400, {"error": {"message": "mal"}})):
            self.assertFalse(facebook.publicar_texto("Aviso"))

    def test_error_red_no_rompe(self):
        import requests
        with mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post",
                           side_effect=requests.ConnectionError("sin red")):
            self.assertFalse(facebook.publicar_texto("Aviso"))

    def test_anti_duplicados_tarjeta(self):
        with tempfile.TemporaryDirectory() as base, \
                tempfile.NamedTemporaryFile(suffix=".png") as img, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post",
                           return_value=FakeResponse(
                               200, {"post_id": "1"})) as post:
            self.assertTrue(facebook.publicar_tarjeta_diaria(
                img.name, "Caption de hoy", "2026-12-18", base_dir=base))
            # Duplicado: no republica, devuelve el id ya publicado
            # para que compartir/ se refresque con la tarjeta de hoy.
            self.assertEqual(facebook.publicar_tarjeta_diaria(
                img.name, "Caption de hoy", "2026-12-18", base_dir=base), "1")
            self.assertEqual(post.call_count, 1)

    def _escribir_estado(self, base, estado):
        import json
        ruta = Path(base) / "docs" / "data" / "facebook-estado.json"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(estado), encoding="utf-8")

    def test_tarjeta_estado_viejo_sin_post_id_no_republica(self):
        # Bug 2026-12-19: el estado viejo guardó la huella del
        # caption SIN enlace para compartir y sin post_id; la
        # corrida nueva (caption redactado distinto y con enlace)
        # republicó la tarjeta. Una tarjeta por fecha: nunca otra.
        with tempfile.TemporaryDirectory() as base, \
                tempfile.NamedTemporaryFile(suffix=".png") as img, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post") as post:
            self._escribir_estado(base, {"tarjeta:2026-12-19": {
                "huella": facebook._huella("Caption de las 06:00"),
                "post_id": None}})
            self.assertFalse(facebook.publicar_tarjeta_diaria(
                img.name, "Caption redactado distinto",
                "2026-12-19", base_dir=base))
            post.assert_not_called()

    def test_tarjeta_estado_legado_solo_huella_no_republica(self):
        with tempfile.TemporaryDirectory() as base, \
                tempfile.NamedTemporaryFile(suffix=".png") as img, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post") as post:
            self._escribir_estado(
                base, {"tarjeta:2026-12-19": "huella-vieja"})
            self.assertFalse(facebook.publicar_tarjeta_diaria(
                img.name, "Otro caption", "2026-12-19", base_dir=base))
            post.assert_not_called()

    def test_tarjeta_dia_siguiente_si_publica(self):
        with tempfile.TemporaryDirectory() as base, \
                tempfile.NamedTemporaryFile(suffix=".png") as img, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post",
                           return_value=FakeResponse(
                               200, {"post_id": "123_999"})) as post:
            self._escribir_estado(base, {"tarjeta:2026-12-19": {
                "huella": "x", "post_id": None}})
            self.assertEqual(facebook.publicar_tarjeta_diaria(
                img.name, "Caption de mañana", "2026-12-20",
                base_dir=base), "123_999")
            self.assertEqual(post.call_count, 1)

    def test_huella_ignora_enlace_compartir(self):
        self.assertEqual(
            facebook._huella("Hola Tempoal"),
            facebook._huella(
                "Hola Tempoal\n\n📲 Compártelo: https://nanarro."
                "github.io/ClimaTempoal/compartir/2026-12-19/"))

    def test_aviso_estado_viejo_sin_enlace_no_republica(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post") as post:
            facebook.registrar_publicado(
                "aviso:lluvia:2026-12-19", "Lluvia fuerte",
                base_dir=base, post_id="123_555")
            self.assertEqual(facebook.publicar_aviso(
                "Lluvia fuerte", clave="aviso:lluvia:2026-12-19",
                base_dir=base), "123_555")
            post.assert_not_called()

    def test_anti_duplicados_aviso(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post",
                           return_value=FakeResponse(200, {"id": "1"})) as post:
            self.assertTrue(facebook.publicar_aviso(
                "Aviso", clave="aviso:lluvia:2026-12-18", base_dir=base))
            # Duplicado: no republica y devuelve el id ya publicado.
            self.assertEqual(facebook.publicar_aviso(
                "Aviso", clave="aviso:lluvia:2026-12-18",
                base_dir=base), "1")
            self.assertEqual(post.call_count, 1)


    def test_texto_presentacion_simple_y_corto(self):
        corta, larga = facebook.texto_presentacion(24.4, 0)
        self.assertLessEqual(len(corta), 100)
        self.assertIn("Tempoal ahora: 24°, despejado", larga)
        self.assertIn("orientado a Protección Civil", larga)
        self.assertIn("No es página oficial", larga)
        for tecnico in ("km/h", "hPa", "mm", "%", "sensación"):
            self.assertNotIn(tecnico, larga)

    def test_actualizar_presentacion_ok_y_sin_repetir(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post",
                           return_value=FakeResponse(
                               200, {"success": True})) as post:
            self.assertTrue(facebook.actualizar_presentacion(
                24.4, 0, base_dir=base))
            url = post.call_args[0][0]
            self.assertTrue(url.endswith("/123"), url)
            data = post.call_args[1]["data"]
            self.assertIn("Tempoal ahora", data["about"])
            self.assertEqual(data["website"], facebook.SITIO_WEB)
            # Mismo clima: no vuelve a llamar a la API.
            self.assertFalse(facebook.actualizar_presentacion(
                24.4, 0, base_dir=base))
            self.assertEqual(post.call_count, 1)
            # Cambia el clima: sí actualiza.
            self.assertTrue(facebook.actualizar_presentacion(
                18.0, 63, base_dir=base))
            self.assertEqual(post.call_count, 2)

    def test_presentacion_sin_permiso_no_rompe(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch("src.facebook.requests.post",
                           return_value=FakeResponse(403, {"error": {
                               "message": "Requires "
                               "pages_manage_metadata"}})):
            self.assertFalse(facebook.actualizar_presentacion(
                24.4, 0, base_dir=base))

    def test_presentacion_sin_secretos_no_llama(self):
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("src.facebook.requests.post") as post:
            self.assertFalse(facebook.actualizar_presentacion(24.4, 0))
            post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
