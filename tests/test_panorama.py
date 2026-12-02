"""
Tests unitarios para el panorama semanal (imagen de 10 días estilo
MeteoAlert, que sale los miércoles junto al reporte diario).
"""

import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from PIL import Image

# Agregar src al path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from src.clima import obtener_datos_panorama
from src.formato import generar_caption_panorama
from src.panorama_semanal import (
    COLOR_FILA,
    COLOR_FONDO,
    _grupos_semana,
    _texto_presion,
    _texto_resumen,
    _tipo_icono_cielo,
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
            'surface_pressure_max': [1023.0, 1018.0, 1021.0, 1021.0,
                                     1019.0, 1026.0, 1026.0, 1025.0],
            'surface_pressure_min': [1013.0, 1008.0, 1011.0, 1011.0,
                                     1009.0, 1016.0, 1016.0, 1015.0],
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
            ('surface_pressure_mean', 1020.0, [1019.0, 1021.0, 1020.0]),
            ('surface_pressure_max', 1022.0, [1021.0, 1023.0, 1022.0]),
            ('surface_pressure_min', 1018.0, [1017.0, 1019.0, 1018.0])]:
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
                         'presion': None, 'presion_max': None,
                         'presion_min': None, 'fuente': 'det'})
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
            'presion_max': 1023.0 - i,
            'presion_min': 1013.0 - i,
            'fuente': 'det' if i < 7 else 'gfs',
        })
    return {'dias': dias}


def _panorama_referencia():
    """
    Panorama con los datos de la muestra v2 aprobada (jueves 3 a
    sábado 12 de diciembre de 2026), para probar grupos, resumen y
    presión con fechas fijas (no depende del día en que corren los
    tests).
    """
    dias = []
    valores = [
        # fecha, max, min, codigo, prob, viento, dir, pmax, pmin
        (3, 27.0, 18.0, 45, 0, 8.0, 135.0, 1007.0, 1002.0),
        (4, 28.0, 20.0, 45, 0, 8.0, 315.0, 1010.0, 1006.0),
        (5, 29.0, 19.0, 45, 0, 8.0, 135.0, 1009.0, 1002.0),
        (6, 29.0, 20.0, 45, 16, 12.0, 270.0, 1007.0, 1001.0),
        (7, 26.0, 20.0, 51, 34, 10.0, 315.0, 1013.0, 1007.0),
        (8, 24.0, 17.0, 3, 10, 7.0, 0.0, 1015.0, 1012.0),
        (9, 27.0, 18.0, 3, 26, 6.0, 90.0, 1014.0, 1006.0),
        (10, 22.0, 16.0, 63, 81, 11.0, 270.0, 1013.0, 1010.0),
        (11, 23.0, 15.0, 80, 45, 10.0, 180.0, 1014.0, 1007.0),
        (12, 24.0, 14.0, 3, 16, 9.0, 135.0, 1009.0, 1005.0),
    ]
    for (dia_mes, tmax, tmin, codigo, prob, viento, vdir,
         pmax, pmin) in valores:
        dias.append({
            'fecha': date(2026, 12, dia_mes),
            'max': tmax, 'min': tmin, 'codigo': codigo,
            'prob_lluvia': prob, 'viento_max': viento,
            'viento_dir': vdir, 'presion': (pmax + pmin) / 2,
            'presion_max': pmax, 'presion_min': pmin,
            'fuente': 'det' if dia_mes < 10 else 'gfs',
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
        # Presión máx/mín: día 1 determinista (índice 1 del fixture)
        self.assertEqual(dias[0]['presion_max'], 1018.0)
        self.assertEqual(dias[0]['presion_min'], 1008.0)
        # Día 8: mediana de los miembros GFS (máx 1022, mín 1018)
        self.assertEqual(dias[7]['presion_max'], 1022.0)
        self.assertEqual(dias[7]['presion_min'], 1018.0)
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
                self.assertEqual(img.size, (1400, 880))
                self.assertEqual(img.mode, "RGB")

    def test_panorama_grafica_lineas(self):
        """La gráfica tiene línea roja de máxima, azul de mínima y
        relleno entre ambas (v2)."""
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            generar_panorama_semanal(_panorama_ejemplo(10), ruta)
            with Image.open(ruta) as img:
                region = img.crop((156, 240, 1372, 420)).convert("RGB")
                datos = list(region.getdata())
                rojos = sum(1 for px in datos
                            if px[0] > 200 and 60 < px[1] < 130
                            and 60 < px[2] < 130)
                azules = sum(1 for px in datos
                             if px[2] > 180 and px[0] < 130
                             and 100 < px[1] < 200)
                # Relleno: rojo acento al 17% sobre el fondo
                relleno = sum(1 for px in datos
                              if abs(px[0] - 46) <= 5
                              and abs(px[1] - 24) <= 5
                              and abs(px[2] - 42) <= 5)
                self.assertGreater(rojos, 100)
                self.assertGreater(azules, 100)
                self.assertGreater(relleno, 500)

    def test_panorama_iconos_cielo(self):
        """La fila CIELO dibuja íconos (día 1: sol, despejado)."""
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "panorama.png")
            generar_panorama_semanal(_panorama_ejemplo(10), ruta)
            with Image.open(ruta) as img:
                # Caja del ícono de la primera columna (centro 217)
                region = img.crop((197, 462, 237, 502)).convert("RGB")
                distintos = sum(1 for px in region.getdata()
                                if px != COLOR_FILA)
                self.assertGreater(distintos, 20)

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


class TestGruposSemana(unittest.TestCase):
    """Encabezados ENTRE SEMANA / FIN DE SEMANA / PRÓXIMA SEMANA (v2)."""

    def test_grupos_semana_referencia(self):
        # Jueves 3 a sábado 12 de diciembre de 2026 (muestra aprobada)
        grupos = _grupos_semana(_panorama_referencia()['dias'])
        self.assertEqual(grupos, [
            ("ENTRE SEMANA", 0, 1),
            ("FIN DE SEMANA", 2, 3),
            ("PRÓXIMA SEMANA", 4, 9),
        ])

    def test_grupos_semana_desde_lunes(self):
        dias = [{'fecha': date(2026, 12, 7) + timedelta(days=i)}
                for i in range(7)]
        grupos = _grupos_semana(dias)
        self.assertEqual(grupos, [
            ("ENTRE SEMANA", 0, 4),
            ("FIN DE SEMANA", 5, 6),
        ])

    def test_grupos_semana_sin_dias(self):
        self.assertEqual(_grupos_semana([]), [])


class TestResumenPie(unittest.TestCase):
    """Línea de resumen al pie (v2): madrugada, lluvia y viento."""

    def test_resumen_referencia(self):
        resumen = _texto_resumen(_panorama_referencia()['dias'])
        self.assertEqual(
            resumen,
            "MADRUGADAS: la más fresca será la del sábado 12, "
            "con 14 °C. LLUVIA: el día más lluvioso será el jueves 10, "
            "con 81%. VIENTO: lo más fuerte, 12 km/h el domingo 6.")

    def test_resumen_sin_datos_vacio(self):
        self.assertEqual(_texto_resumen([]), "")
        dias = [{'fecha': date(2026, 12, 3), 'max': None, 'min': None,
                 'prob_lluvia': None, 'viento_max': None}]
        self.assertEqual(_texto_resumen(dias), "")

    def test_resumen_solo_lluvia(self):
        dias = [{'fecha': date(2026, 12, 3), 'max': None, 'min': None,
                 'prob_lluvia': 70, 'viento_max': None}]
        self.assertEqual(
            _texto_resumen(dias),
            "LLUVIA: el día más lluvioso será el jueves 3, con 70%.")


class TestTextoPresion(unittest.TestCase):
    """Fila PRESIÓN como par máx/mín (v2), con respaldos."""

    def test_par_max_min(self):
        self.assertEqual(
            _texto_presion({'presion_max': 1007.0,
                            'presion_min': 1002.0,
                            'presion': 1005.0}),
            "1007/1002")

    def test_solo_media(self):
        self.assertEqual(
            _texto_presion({'presion_max': None, 'presion_min': None,
                            'presion': 1018.0}),
            "1018")

    def test_sin_datos(self):
        self.assertEqual(
            _texto_presion({'presion_max': None, 'presion_min': None,
                            'presion': None}),
            "—")


class TestTipoIconoCielo(unittest.TestCase):
    """Ícono que corresponde a cada etiqueta de cielo (v2)."""

    def test_tipos(self):
        self.assertEqual(_tipo_icono_cielo("Niebla"), "niebla")
        self.assertEqual(_tipo_icono_cielo("Despejado"), "sol")
        self.assertEqual(_tipo_icono_cielo("Soleado"), "sol")
        self.assertEqual(_tipo_icono_cielo("Nublado"), "nube")
        self.assertEqual(_tipo_icono_cielo("Llovizna"), "llovizna")
        self.assertEqual(_tipo_icono_cielo("Lluvia"), "lluvia")
        self.assertEqual(_tipo_icono_cielo("Chubascos"), "chubascos")
        self.assertEqual(_tipo_icono_cielo("Tormenta"), "tormenta")
        self.assertEqual(_tipo_icono_cielo("Nieve"), "nieve")
        self.assertIsNone(_tipo_icono_cielo("—"))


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
