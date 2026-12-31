"""Guardado de estado reintentable (fallo 30 dic 2026, 19:00).

Si otro workflow commitea el mismo JSON de estado mientras una
corrida publica, el rebase choca: fusionar por significado evita
perder el anti-spam y duplicar el aviso en la siguiente corrida.
"""
import importlib.util
import os
import unittest

RUTA = os.path.join(os.path.dirname(__file__), "..", "scripts",
                    "fusionar_estado.py")
spec = importlib.util.spec_from_file_location("fusionar_estado", RUTA)
fusionar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fusionar)


class TestFusionarEstado(unittest.TestCase):
    def test_alertas_union_avisados_no_pierde_ninguno(self):
        a = {"avisados": {"niebla:2026-12-31": 1},
             "snapshot": {"2026-12-31": {"tmax": 26.1}},
             "ultima_revision": "2026-12-30T18:59:00-06:00"}
        b = {"avisados": {"frio:2026-12-31": 2},
             "snapshot": {"2026-12-31": {"tmax": 25.0}},
             "ultima_revision": "2026-12-30T13:25:00-06:00"}
        r = fusionar.fusionar_alertas(a, b)
        self.assertEqual(r["avisados"],
                         {"niebla:2026-12-31": 1,
                          "frio:2026-12-31": 2})
        self.assertEqual(r["snapshot"]["2026-12-31"]["tmax"], 26.1)
        self.assertEqual(r["ultima_revision"],
                         "2026-12-30T18:59:00-06:00")

    def test_alertas_severidad_mayor_gana(self):
        a = {"avisados": {"lluvia:2026-12-31": 1},
             "ultima_revision": "2026-12-30T18:59:00-06:00"}
        b = {"avisados": {"lluvia:2026-12-31": 3},
             "ultima_revision": "2026-12-30T13:25:00-06:00"}
        r = fusionar.fusionar_alertas(a, b)
        self.assertEqual(r["avisados"]["lluvia:2026-12-31"], 3)

    def test_facebook_union_y_post_id_gana(self):
        a = {"tarjeta:2026-12-30": {"huella": "x"},
             "aviso:1": {"huella": "y", "post_id": "123"}}
        b = {"tarjeta:2026-12-30": {"huella": "x",
                                    "post_id": "456"},
             "tarjeta:2026-12-29": {"huella": "z"}}
        r = fusionar.fusionar_facebook(a, b)
        self.assertEqual(r["tarjeta:2026-12-30"]["post_id"], "456")
        self.assertIn("tarjeta:2026-12-29", r)
        self.assertIn("aviso:1", r)

    def test_cards_union_por_archivo(self):
        a = {"cards": [{"file": "a.jpg",
                        "sent_at": "2026-12-30T06:00:00-06:00"}]}
        b = {"cards": [{"file": "b.jpg",
                        "sent_at": "2026-12-29T06:00:00-06:00"}]}
        r = fusionar.fusionar_cards(a, b)
        self.assertEqual([c["file"] for c in r["cards"]],
                         ["a.jpg", "b.jpg"])


if __name__ == "__main__":
    unittest.main()
