"""
Tests unitarios para el panorama semanal (imagen de 10 días estilo
MeteoAlert, que sale los miércoles junto al reporte diario).
"""

import os
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest.mock import patch

from PIL import Image

# Agregar src al path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from src.clima import obtener_datos_panorama
from src.formato import generar_caption_panorama
from src.panorama_semanal import (
    COLOR_FONDO,
    etiqueta_cielo,
    generar_panorama_semanal,
)
from src.utils import obtener_hora_mexico

HOY = obtener_hora_mexico().date()
MANANA = HOY + timedelta(days=1)


def _fechas(n):
    """Fechas ISO desde hoy (n días)."""
    return [(HOY + timedelta(days=i)).isoformat() for i in range(n)]


def _det_ejemplo():
    """JSON determinista sintético (8 días: hoy + 7)."""
    tiempos = _fechas(8)
    return {
        'daily': {
            'time': tiempos,
            'temperature_2m_max': [26.0, 27.0, 28.0, 29.0, 28.0, 27.0,
                                   26.0, 25.0],
            'temperature_2m_min': [18.0, 19.0, 20.0, 22.0, 23.0, 22.0,
                                   21.0, 20.0],
            'weather_code': [0, 1, 2, 3, 61, 80, 0, 45],
            'precipitation_probability_max': [0, 5, 10, 20, 80, 60, 0, 5],
            'wind_speed_10m_max': [10.0, 22.0, 37.0, 21.0, 27.0, 26.0,
                                   44.0, 37.0],
            'wind_direction_10m_dominant': [90.0, 90.0, 135.0, 90.0,
                                            350.0, 0.0, 0.0, 90.0],
            'surface_pressure_mean': [1018.0, 1013.0, 1016.0, 1016.0,
                                      1014.0, 1021.0, 1021.0, 1020.0],
        }
    }


def _gfs_ejemplo():
    """
    Ensemble GFS sintético (11 días: hoy + 10) con control + 3
    miembros. Día 8 (índice 8): máximas 26/25/27/26 (mediana 26),
    mínimas 19/18/20/19 (mediana 19), lluvia 0.5/0.0/0.3/0.0
    (2 de 4 > 0.1 mm = 50%), viento 20/18/22/20 (mediana 20),
    dirección 350/340/10/0 (sectores N, N, N, N → 0°).
    """
    tiempos = _fechas(11)
    daily = {'time': tiempos}
    for var, control, miembros in [
            ('temperature_2m_max', 26.0, [25.0, 27.0, 26.0]),
            ('temperature_2m_min', 19.0, [18.0, 20.0, 19.0]),
            ('precipitation_sum', 0.5, [0.0, 0.3, 0.0]),
            ('wind_speed_10m_max', 20.0, [18.0, 22.0, 20.0]),
            ('wind_direction_10m_dominant', 350.0, [340.0, 10.0, 0.0]),
            ('surface_pressure_mean', 1020.0, [1019.0, 1021.0, 1020.0])]:
        daily[var] = [control] * 11
        for m, valor in enumerate(miembros, start=1):
            arr = [control] * 11
            arr[8] = valor
            arr[9] = valor
            arr[10] = valor
            daily[f'{var}_member{m:02d}'] = arr
    return {'daily': daily}


def _panorama_ejemplo(n=10, con_huecos=False):
    """Panorama sintético ya procesado (como lo devuelve clima.py)."""
    dias = []
    codigos = [0, 1, 2, 3, 61, 80, 0, 45, None, None]
    for i in range(n):
        fecha = MANANA + timedelta(days=i)
        if con_huecos and i == 4:
            dias.append({'fecha': fecha, 'max': None, 'min': None,
                         'codigo': None, 'prob_lluvia': None,
                         'viento_max': None, 'viento_dir': None,
                         'presion': None, 'fuente': 'det'})
            continue
        dias.append({
            'fecha': fecha,
            'max': 26.0 + (i % 4),
            'min': 18.0 + (i % 3),
            'codigo': codigos[i] if i < len(codigos) else None,
            'prob_lluvia': [0, 5, 10, 20, 80, 60, 0, 5, 50, 30][i],
            'viento_max': 10.0 + 3 * i,
            'viento_dir': [90.0, 90.0, 135.0, 90.0, 350.0, 0.0, 0.0,
                           90.0, 350.0, 45.0][i],
            'presion': 1018.0 - i,
            'fuente': 'det' if i < 7 else 'gfs',
        })
    return {'dias': dias}


class TestObtenerDatosPanorama(unittest.TestCase):

    @patch('src.clima._pedir_json_con_reintentos')
    def test_panorama_10_dias(self, pedir):
        pedir.side_effect = [_det_ejemplo(), _gfs_ejemplo()]
        datos = obtener_datos_panorama(hoy=HOY)
        self.assertIsNotNone(datos)
        dias = datos['dias']
        self.assertEqual(len(dias), 10)
        # Día 1 (mañana): determinista
        self.assertEqual(dias[0]['fecha'], MANANA)
        self.assertEqual(dias[0]['max'], 27.0)
        self.assertEqual(dias[0]['min'], 19.0)
        self.assertEqual(dias[0]['codigo'], 1)
        self.assertEqual(dias[0]['prob_lluvia'], 5)
        self.assertEqual(dias[0]['fuente'], 'det')
        # Días 1-7 deterministas, días 8-10 GFS
        self.assertEqual(
            [d['fuente'] for d in dias],
            ['det'] * 7 + ['gfs'] * 3)
        # Día 8: mediana de los miembros GFS (máx 26, mín 19)
        self.assertEqual(dias[7]['max'], 26.0)
        self.assertEqual(dias[7]['min'], 19.0)
        # Día 8: 2 de 4 miembros con lluvia > 0.1 mm = 50%
        self.assertEqual(dias[7]['prob_lluvia'], 50)
        self.assertEqual(dias[7]['viento_max'], 20.0)
        self.assertEqual(dias[7]['viento_dir'], 0.0)
        self.assertEqual(dias[7]['presion'], 1020.0)
        self.assertIsNone(dias[7]['codigo'])

    @patch('src.clima._pedir_json_con_reintentos')
    def test_panorama_sin_gfs_7_dias(self, pedir):
        pedir.side_effect = [_det_ejemplo(), None]
        datos = obtener_datos_panorama(hoy=HOY)
        self.assertIsNotNone(datos)
        self.assertEqual(len(datos['dias']), 7)
        self.assertTrue(
            all(d['fuente'] == 'det' for d in datos['dias']))

    @patch('src.clima._pedir_json_con_reintentos')
    def test_panorama_sin_determinista_usa_gfs(self, pedir):
        pedir.side_effect = [None, _gfs_ejemplo()]
        datos = obtener_datos_panorama(hoy=HOY)
        self.assertIsNotNone(datos)
        # El GFS cubre los 10 días (mañana en adelante)
        self.assertEqual(len(datos['dias']), 10)
        self.assertTrue(
            all(d['fuente'] == 'gfs' for d in datos['dias']))

    @patch('src.clima._pedir_json_con_reintentos')
    def test_panorama_todo_falla_none(self, pedir):
        pedir.side_effect = [None, None]
        self.assertIsNone(obtener_datos_panorama(hoy=HOY))


class TestEtiquetaCielo(unittest.TestCase):

    def test_codigos_wmo(self):
        self.assertEqual(etiqueta_cielo(0), "Despejado")
        self.assertEqual(etiqueta_cielo(3), "Nublado")
        self.assertEqual(etiqueta_cielo(61), "Lluvia lig.")
        self.assertEqual(etiqueta_cielo(95), "Tormenta")
        self.assertEqual(etiqueta_cielo(45), "Niebla")

    def test_derivada_de_probabilidad_sin_codigo(self):
        self.assertEqual(etiqueta_cielo(None, 80), "Lluvia")
        self.assertEqual(etiqueta_cielo(None, 45), "Chubascos")
        self.assertEqual(etiqueta_cielo(None, 20), "Nublado")
        self.assertEqual(etiqueta_cielo(None, 5), "Despejado")
        self.assertEqual(etiqueta_cielo(None, None), "—")


class TestGenerarPanorama(unittest.TestCase):

    def test_panorama_10_dias(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            salida = generar_panorama_semanal(
                _panorama_ejemplo(10), ruta)
            self.assertEqual(salida, ruta)
            self.assertTrue(os.path.exists(ruta))
            with Image.open(ruta) as img:
                self.assertEqual(img.size, (1400, 780))
                self.assertEqual(img.mode, "RGB")

    def test_panorama_7_dias(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            salida = generar_panorama_semanal(
                _panorama_ejemplo(7), ruta)
            self.assertEqual(salida, ruta)
            self.assertTrue(os.path.exists(ruta))

    def test_panorama_datos_faltantes_no_truena(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            salida = generar_panorama_semanal(
                _panorama_ejemplo(10, con_huecos=True), ruta)
            self.assertEqual(salida, ruta)
            self.assertTrue(os.path.exists(ruta))

    def test_panorama_sin_dias_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            self.assertIsNone(
                generar_panorama_semanal({'dias': []}, ruta))
            self.assertIsNone(generar_panorama_semanal(None, ruta))
            self.assertFalse(os.path.exists(ruta))


class TestLogosPanorama(unittest.TestCase):
    """Logos oficiales en el encabezado (1400x780, derecha, 78 px)."""

    def _pixeles_no_fondo(self, ruta, caja):
        """Cuántos píxeles de la caja difieren del fondo."""
        with Image.open(ruta) as img:
            region = img.crop(caja).convert("RGB")
            return sum(1 for px in region.getdata()
                       if px != COLOR_FONDO)

    def test_panorama_con_logos_por_defecto(self):
        # Los dos PNG oficiales existen en assets/logos.
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            salida = generar_panorama_semanal(
                _panorama_ejemplo(10), ruta)
            self.assertEqual(salida, ruta)
            # La zona de logos (derecha del encabezado) tiene
            # contenido: emblemas y texto, no solo fondo.
            self.assertGreater(
                self._pixeles_no_fondo(ruta, (1230, 28, 1372, 106)),
                500)

    def test_panorama_con_logos_explicitos(self):
        base = os.path.join(os.path.dirname(__file__), '..',
                            'assets', 'logos')
        rutas = [os.path.join(base, 'proteccion_civil.png'),
                 os.path.join(base, 'gobierno_municipal.png')]
        self.assertTrue(all(os.path.exists(r) for r in rutas))
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            salida = generar_panorama_semanal(
                _panorama_ejemplo(10), ruta, rutas_logos=rutas)
            self.assertEqual(salida, ruta)
            self.assertGreater(
                self._pixeles_no_fondo(ruta, (1230, 28, 1372, 106)),
                500)

    def test_panorama_sin_logos_no_truena(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            salida = generar_panorama_semanal(
                _panorama_ejemplo(10), ruta, rutas_logos=[])
            self.assertEqual(salida, ruta)
            # Sin logos, la zona del encabezado es solo fondo.
            self.assertEqual(
                self._pixeles_no_fondo(ruta, (1230, 28, 1372, 106)),
                0)

    def test_panorama_logos_faltantes_no_truena(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            salida = generar_panorama_semanal(
                _panorama_ejemplo(10), ruta,
                rutas_logos=['/no/existe/logo.png'])
            self.assertEqual(salida, ruta)
            self.assertTrue(os.path.exists(ruta))


class TestCaptionPanorama(unittest.TestCase):

    def test_caption_con_datos(self):
        caption = generar_caption_panorama(_panorama_ejemplo(10))
        self.assertIn("LA SEMANA EN TEMPOAL", caption)
        self.assertIn("29 °C", caption)   # máxima más alta (día 4)
        self.assertIn("18 °C", caption)   # mínima más baja (día 1)
        self.assertIn("80%", caption)     # día más lluvioso (día 5)
        self.assertIn("ensemble GFS", caption)
        self.assertLessEqual(len(caption), 1000)

    def test_caption_7_dias_sin_gfs(self):
        caption = generar_caption_panorama(_panorama_ejemplo(7))
        self.assertIn("LA SEMANA EN TEMPOAL", caption)
        self.assertNotIn("ensemble GFS", caption)
        self.assertLessEqual(len(caption), 1000)

    def test_caption_sin_datos(self):
        self.assertEqual(generar_caption_panorama(None),
                         "📅 <b>LA SEMANA EN TEMPOAL</b>")
        self.assertEqual(generar_caption_panorama({'dias': []}),
                         "📅 <b>LA SEMANA EN TEMPOAL</b>")


if __name__ == "__main__":
    unittest.main()
