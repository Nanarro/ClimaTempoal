import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src import compartir, facebook


class TestEnlace(unittest.TestCase):
    def test_enlace_con_sufijo(self):
        self.assertEqual(
            compartir.enlace_compartir("2026-12-19"),
            "https://nanarro.github.io/ClimaTempoal/compartir/"
            "2026-12-19/")

    def test_texto_con_enlace_no_duplica(self):
        una = compartir.texto_con_enlace("Hola Tempoal", "2026-12-19")
        self.assertIn("Compártelo:", una)
        self.assertEqual(compartir.texto_con_enlace(una, "2026-12-19"),
                         una)

    def test_permalink(self):
        self.assertEqual(
            compartir.permalink_desde_id("61597672744047_122099107209589091"),
            "https://www.facebook.com/61597672744047/posts/"
            "122099107209589091/")
        self.assertEqual(
            compartir.permalink_desde_id("12345"),
            "https://www.facebook.com/photo/?fbid=12345")
        self.assertEqual(compartir.permalink_desde_id(None),
                         compartir.PAGINA_FACEBOOK)


class TestPaginaCompartir(unittest.TestCase):
    def test_tarjeta_og_y_redireccion(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = compartir.actualizar_compartir_tarjeta(
                "111_222", "<b>Hoy</b> soleado en Tempoal",
                entrada_archivo={"file": "archive/cards/2026-12-19.jpg"},
                base_dir=tmp)
            html = Path(ruta).read_text(encoding="utf-8")
            self.assertIn('property="og:image" content="https://'
                          'nanarro.github.io/ClimaTempoal/archive/'
                          'cards/2026-12-19.jpg"', html)
            self.assertIn("https://www.facebook.com/111/posts/222/",
                          html)
            self.assertIn("location.replace", html)
            self.assertNotIn("<b>", html)

    def test_aviso_imagen_defecto(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = compartir.actualizar_compartir_aviso(
                "111_333", "Lluvia fuerte esta noche", base_dir=tmp)
            html = Path(ruta).read_text(encoding="utf-8")
            self.assertIn(compartir.IMAGEN_DEFECTO, html)
            self.assertIn("Aviso de clima", html)


class TestFacebookDevuelveId(unittest.TestCase):
    def setUp(self):
        os.environ["FB_PAGE_ID"] = "111"
        os.environ["FB_PAGE_TOKEN"] = "secreto-de-prueba"

    def tearDown(self):
        os.environ.pop("FB_PAGE_ID", None)
        os.environ.pop("FB_PAGE_TOKEN", None)

    def test_tarjeta_caption_con_enlace_y_devuelve_id(self):
        respuesta = MagicMock(status_code=200)
        respuesta.json.return_value = {"post_id": "111_222", "id": "9"}
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "tarjeta.png"
            img.write_bytes(b"png")
            with patch.object(facebook.requests, "post",
                              return_value=respuesta) as post:
                post_id = facebook.publicar_tarjeta_diaria(
                    str(img), "Hola Tempoal", "2026-12-19",
                    base_dir=tmp)
            self.assertEqual(post_id, "111_222")
            caption = post.call_args[1]["data"]["caption"]
            self.assertIn("compartir/2026-12-19/", caption)
            # Segunda vez: anti-duplicados, no vuelve a publicar
            with patch.object(facebook.requests, "post",
                              return_value=respuesta) as post2:
                self.assertFalse(facebook.publicar_tarjeta_diaria(
                    str(img), "Hola Tempoal", "2026-12-19",
                    base_dir=tmp))
                post2.assert_not_called()

    def test_aviso_devuelve_id(self):
        respuesta = MagicMock(status_code=200)
        respuesta.json.return_value = {"id": "111_333"}
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(facebook.requests, "post",
                              return_value=respuesta) as post:
                post_id = facebook.publicar_aviso(
                    "Lluvia fuerte", clave="aviso:x", base_dir=tmp)
            self.assertEqual(post_id, "111_333")
            self.assertIn("compartir/aviso-",
                          post.call_args[1]["data"]["message"])


if __name__ == "__main__":
    unittest.main()
