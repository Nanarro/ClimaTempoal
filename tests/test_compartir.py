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

    def test_sin_funcion_que_agregue_enlace_al_texto(self):
        # Desde el 2026-12-21 ningún texto público lleva el enlace
        # «Compártelo» (en Facebook parece sospechoso).
        self.assertFalse(hasattr(compartir, "texto_con_enlace"))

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

    def test_raiz_es_la_tarjeta_del_dia_y_manana_la_reemplaza(self):
        import json as _json
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "docs" / "archive").mkdir(parents=True)
            (base / "docs" / "archive" / "cards.json").write_text(
                _json.dumps({"cards": [
                    {"file": "archive/cards/2026-12-19_060000_1.jpg",
                     "date": "2026-12-19",
                     "sent_at": "2026-12-19T06:00:00"},
                    {"file": "archive/cards/2026-12-18_060000_1.jpg",
                     "date": "2026-12-18",
                     "sent_at": "2026-12-18T06:00:00"}]}),
                encoding="utf-8")
            # Sin entrada_archivo: sale del historial, la de hoy.
            compartir.actualizar_compartir_tarjeta(
                "111_222", "Hoy soleado, salgan tranquilos",
                base_dir=tmp, fecha="2026-12-19")
            raiz = (base / "docs" / "compartir" /
                    "index.html").read_text(encoding="utf-8")
            sub = (base / "docs" / "compartir" / "2026-12-19" /
                   "index.html").read_text(encoding="utf-8")
            for pagina in (raiz, sub):
                self.assertIn("archive/cards/2026-12-19_060000_1.jpg",
                              pagina)
                self.assertIn("Hoy soleado, salgan tranquilos", pagina)
                self.assertIn("https://www.facebook.com/111/posts/222/",
                              pagina)
            self.assertIn('og:url" content="https://nanarro.github.io/'
                          'ClimaTempoal/compartir/"', raiz)
            self.assertIn("compartir/2026-12-19/", sub)
            # Un aviso NO pisa la raíz; solo su subpágina.
            compartir.actualizar_compartir_aviso(
                "111_333", "Lluvia fuerte", base_dir=tmp, clave="a:1")
            self.assertEqual(raiz, (base / "docs" / "compartir" /
                             "index.html").read_text(encoding="utf-8"))
            # Mañana la tarjeta nueva reemplaza la raíz sola.
            compartir.actualizar_compartir_tarjeta(
                "111_444", "Mañana nublado",
                entrada_archivo={"file": "archive/cards/2026-12-20.jpg"},
                base_dir=tmp, fecha="2026-12-20")
            raiz2 = (base / "docs" / "compartir" /
                     "index.html").read_text(encoding="utf-8")
            self.assertIn("archive/cards/2026-12-20.jpg", raiz2)
            self.assertIn("https://www.facebook.com/111/posts/444/", raiz2)
            # Una corrida vieja no degrada la raíz.
            compartir.actualizar_compartir_tarjeta(
                "111_222", "Hoy soleado",
                entrada_archivo={"file": "archive/cards/2026-12-19.jpg"},
                base_dir=tmp, fecha="2026-12-19")
            self.assertEqual(raiz2, (base / "docs" / "compartir" /
                              "index.html").read_text(encoding="utf-8"))

    def test_sin_post_id_raiz_hoy_apunta_a_la_pagina(self):
        # Ya publicado hoy pero estado viejo sin post_id: la raíz
        # igual sale con la tarjeta/texto de hoy y redirige a la
        # página (aceptable), sin republicar para conseguir el id.
        with tempfile.TemporaryDirectory() as tmp:
            compartir.actualizar_compartir_tarjeta(
                None, "Hoy soleado en Tempoal",
                entrada_archivo={"file": "archive/cards/2026-12-19.jpg"},
                base_dir=tmp, fecha="2026-12-19")
            raiz = (Path(tmp) / "docs" / "compartir" /
                    "index.html").read_text(encoding="utf-8")
            self.assertIn("archive/cards/2026-12-19.jpg", raiz)
            self.assertIn("Hoy soleado en Tempoal", raiz)
            self.assertIn(compartir.PAGINA_FACEBOOK, raiz)

    def test_sin_post_id_no_degrada_permalink_de_hoy(self):
        with tempfile.TemporaryDirectory() as tmp:
            compartir.actualizar_compartir_tarjeta(
                "111_222", "Hoy soleado",
                entrada_archivo={"file": "archive/cards/2026-12-19.jpg"},
                base_dir=tmp, fecha="2026-12-19")
            compartir.actualizar_compartir_tarjeta(
                None, "Hoy soleado, texto refrescado",
                entrada_archivo={"file": "archive/cards/2026-12-19.jpg"},
                base_dir=tmp, fecha="2026-12-19")
            raiz = (Path(tmp) / "docs" / "compartir" /
                    "index.html").read_text(encoding="utf-8")
            self.assertIn("https://www.facebook.com/111/posts/222/",
                          raiz)
            self.assertIn("texto refrescado", raiz)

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

    def test_tarjeta_caption_sin_enlace_y_devuelve_id(self):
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
            self.assertNotIn("Compártelo", caption)
            self.assertNotIn("nanarro.github.io", caption)
            # Segunda vez: anti-duplicados, no vuelve a publicar,
            # pero devuelve el id ya publicado para refrescar
            # compartir/ sin duplicar el post.
            with patch.object(facebook.requests, "post",
                              return_value=respuesta) as post2:
                self.assertEqual(facebook.publicar_tarjeta_diaria(
                    str(img), "Hola Tempoal", "2026-12-19",
                    base_dir=tmp), "111_222")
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
            mensaje = post.call_args[1]["data"]["message"]
            self.assertNotIn("Compártelo", mensaje)
            self.assertNotIn("nanarro.github.io", mensaje)


if __name__ == "__main__":
    unittest.main()
