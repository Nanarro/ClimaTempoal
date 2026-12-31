"""
Tests unitarios para la tarjeta diaria de pronóstico (imagen).
"""

import os
import sys
import unittest
from datetime import date

from PIL import Image, ImageDraw

# Agregar src al path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import src.tarjeta as tarjeta_mod
from src.formato import (
    direccion_viento_texto,
    etiqueta_bloque,
    generar_caption_tarjeta,
    generar_conclusiones_bloques,
    nivel_confianza,
    obtener_bloques_diarios,
)
from src.tarjeta import (
    DIR_FONDOS,
    _dibujar_esferas_navidad,
    generar_tarjeta_diaria,
    seleccionar_fondo,
    texto_cuenta_regresiva,
)


def _datos_ejemplo():
    """Datos sintéticos con el formato de Open-Meteo para un día de norte."""
    horas = []
    temps = []
    sens = []
    probs = []
    lluvias = []
    vientos = []
    rafagas = []
    dirs = []
    presiones = []
    nubes = []
    codigos = []
    for h in range(24):
        horas.append(f"2026-11-24T{h:02d}:00")
        temps.append(17.0 + 0.2 * h if h < 12 else 21.0 - 0.3 * (h - 12))
        sens.append(temps[-1] - 1.0)
        probs.append(80 if h < 12 else (60 if h < 18 else 40))
        lluvias.append(0.5 if h < 12 else 0.1)
        vientos.append(12.0 + h * 0.8)
        rafagas.append(vientos[-1] * 1.5)
        dirs.append(350.0)  # Viento del norte
        presiones.append(1019.0 + h * 0.1)
        nubes.append(90 if h < 12 else 60)
        codigos.append(61 if h < 12 else 3)
    return {
        'hourly': {
            'time': horas,
            'temperature_2m': temps,
            'apparent_temperature': sens,
            'precipitation_probability': probs,
            'precipitation': lluvias,
            'weather_code': codigos,
            'wind_speed_10m': vientos,
            'wind_gusts_10m': rafagas,
            'wind_direction_10m': dirs,
            'surface_pressure': presiones,
            'cloud_cover': nubes,
        },
        'daily': {
            'time': ['2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27',
                     '2026-11-28', '2026-11-29', '2026-11-30'],
            'temperature_2m_max': [21.0, 22.0, 23.0, 22.0, 21.0, 20.0, 20.0],
            'temperature_2m_min': [16.0, 15.0, 16.0, 15.0, 14.0, 14.0, 13.0],
            'apparent_temperature_max': [20.0, 21.0, 22.0, 21.0, 20.0, 19.0, 19.0],
            'apparent_temperature_min': [15.0, 14.0, 15.0, 14.0, 13.0, 13.0, 12.0],
            'sunrise': ['2026-11-24T06:30', '2026-11-25T06:31',
                        '2026-11-26T06:31', '2026-11-27T06:32',
                        '2026-11-28T06:32', '2026-11-29T06:33',
                        '2026-11-30T06:33'],
            'sunset': ['2026-11-24T17:45', '2026-11-25T17:45',
                       '2026-11-26T17:45', '2026-11-27T17:45',
                       '2026-11-28T17:44', '2026-11-29T17:44',
                       '2026-11-30T17:44'],
            'uv_index_max': [5.0, 6.0, 6.0, 5.0, 5.0, 4.0, 4.0],
            'precipitation_probability_max': [80, 60, 40, 30, 20, 10, 10],
            'precipitation_sum': [5.0, 3.0, 1.0, 0.5, 0.0, 0.0, 0.0],
            'wind_speed_10m_max': [30.0, 25.0, 20.0, 18.0, 15.0, 12.0, 12.0],
            'wind_gusts_10m_max': [45.0, 38.0, 30.0, 27.0, 22.0, 18.0, 18.0],
            'wind_direction_10m_dominant': [350.0, 340.0, 20.0, 45.0, 90.0, 90.0, 90.0],
            'weather_code': [61, 61, 3, 2, 1, 0, 0],
        },
        'current': {
            'temperature_2m': 17.0,
            'apparent_temperature': 16.0,
            'relative_humidity_2m': 85,
            'weather_code': 61,
            'wind_speed_10m': 15.0,
        },
    }


class TestBloquesDiarios(unittest.TestCase):
    """Tests para el resumen de bloques mañana/tarde/noche."""

    def test_tres_bloques(self):
        bloques = obtener_bloques_diarios(_datos_ejemplo())
        self.assertEqual(len(bloques), 3)
        self.assertEqual([b['nombre'] for b in bloques],
                         ["POR LA MAÑANA", "TARDE", "NOCHE"])

    def test_conclusion_manana_dice_por_la_manana(self):
        """La viñeta de la mañana dice 'POR LA MAÑANA', no 'MAÑANA':
        'mañana' sola se confunde con el día siguiente."""
        conclusiones = generar_conclusiones_bloques(_datos_ejemplo())
        self.assertEqual(len(conclusiones), 3)
        self.assertIn("<b>POR LA MAÑANA (06–12 h):</b>",
                      conclusiones[0])

    def test_bloque_manana_lluvioso(self):
        bloques = obtener_bloques_diarios(_datos_ejemplo())
        manana = bloques[0]
        self.assertEqual(manana['prob_max'], 80)
        self.assertEqual(manana['viento_dir'], "NORTE")
        self.assertIsNotNone(manana['presion_media'])
        self.assertGreater(manana['presion_media'], 1000)

    def test_direccion_viento(self):
        self.assertEqual(direccion_viento_texto(0), "NORTE")
        self.assertEqual(direccion_viento_texto(350), "NORTE")
        self.assertEqual(direccion_viento_texto(90), "ESTE")
        self.assertEqual(direccion_viento_texto(180), "SUR")
        self.assertEqual(direccion_viento_texto(270), "OESTE")

    def test_etiqueta_bloque(self):
        # El fixture de la mañana es lluvia constante (código 61,
        # prob 80%): la etiqueta dice LLUVIA, igual que su foto.
        bloques = obtener_bloques_diarios(_datos_ejemplo())
        self.assertEqual(etiqueta_bloque(bloques[0]), "LLUVIA")

    def test_nivel_confianza(self):
        bloques = obtener_bloques_diarios(_datos_ejemplo())
        nivel, segmentos = nivel_confianza(bloques)
        self.assertIn(nivel, ("BAJA", "MEDIA", "ALTA"))
        self.assertTrue(1 <= segmentos <= 4)


class TestConclusiones(unittest.TestCase):
    """Tests para las conclusiones narradas por bloque."""

    def test_tres_conclusiones(self):
        conclusiones = generar_conclusiones_bloques(_datos_ejemplo())
        self.assertEqual(len(conclusiones), 3)
        for texto in conclusiones:
            self.assertIn("•", texto)

    def test_caption_corto(self):
        caption = generar_caption_tarjeta(_datos_ejemplo())
        self.assertTrue(len(caption) > 0)
        # Límite de Telegram para captions: 1024 caracteres
        self.assertLessEqual(len(caption), 1024)

    NARRATIVA_EJEMPLO = (
        "Hoy lloverá todo el día, más fuerte por la noche, con "
        "temperaturas estables entre 13 y 15 °C. Lleva paraguas.")

    def test_caption_con_narrativa_mezcla_parrafo_y_viñetas(self):
        caption = generar_caption_tarjeta(
            _datos_ejemplo(), narrativa_dia=self.NARRATIVA_EJEMPLO)
        self.assertLessEqual(len(caption), 1024)
        self.assertIn(self.NARRATIVA_EJEMPLO, caption)
        self.assertEqual(caption.count("•"), 3)
        # La narrativa va antes que la primera viñeta.
        self.assertLess(caption.index("Hoy lloverá"),
                        caption.index("•"))

    def test_caption_sin_narrativa_solo_viñetas(self):
        caption = generar_caption_tarjeta(_datos_ejemplo())
        self.assertEqual(caption.count("•"), 3)
        self.assertNotIn("Hoy lloverá", caption)

    def test_caption_largo_recorta_narrativa_no_bloques(self):
        # Auditoría 23 dic 2026: los 3 bloques son obligatorios;
        # se recorta la narrativa, nunca se tira la noche.
        narrativa = ("Hoy lloverá todo el día. " * 36).strip()
        caption = generar_caption_tarjeta(
            _datos_ejemplo(), narrativa_dia=narrativa)
        self.assertLessEqual(len(caption), 1000)
        self.assertEqual(caption.count("•"), 3)
        for bloque in ("POR LA MAÑANA", "TARDE", "NOCHE"):
            self.assertIn(bloque, caption)

    def test_caption_narrativa_enorme_se_recorta_por_palabras(self):
        # Narrativa de ~1100 caracteres: ni sola cabe, así que se
        # recorta por palabras y termina en "…".
        narrativa = ("Hoy lloverá todo el día. " * 44).strip()
        caption = generar_caption_tarjeta(
            _datos_ejemplo(), narrativa_dia=narrativa)
        self.assertLessEqual(len(caption), 1000)
        self.assertEqual(caption.count("•"), 3)
        self.assertIn("…", caption)
        self.assertIn("Hoy lloverá todo el día", caption)


class TestTarjetaImagen(unittest.TestCase):
    """Tests para la generación de la imagen de la tarjeta."""

    def test_genera_png(self):
        ruta = "/tmp/tarjeta_test.png"
        if os.path.exists(ruta):
            os.remove(ruta)
        resultado = generar_tarjeta_diaria(_datos_ejemplo(), ruta)
        self.assertEqual(resultado, ruta)
        self.assertTrue(os.path.exists(ruta))
        self.assertGreater(os.path.getsize(ruta), 10000)
        from PIL import Image
        with Image.open(ruta) as img:
            self.assertEqual(img.size, (1200, 800))
            self.assertEqual(img.format, "PNG")
        os.remove(ruta)

    def test_genera_png_con_dos_logos(self):
        # Los dos logos oficiales en el encabezado; ambos archivos
        # existen en assets/logos y la tarjeta sale en 1200x800.
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "assets", "logos")
        rutas = [
            os.path.join(base, "proteccion_civil.png"),
            os.path.join(base, "gobierno_municipal.png"),
        ]
        for ruta_logo in rutas:
            self.assertTrue(os.path.exists(ruta_logo), ruta_logo)
        ruta = "/tmp/tarjeta_test_logos.png"
        if os.path.exists(ruta):
            os.remove(ruta)
        resultado = generar_tarjeta_diaria(
            _datos_ejemplo(), ruta, rutas_logos=rutas)
        self.assertEqual(resultado, ruta)
        self.assertTrue(os.path.exists(ruta))
        from PIL import Image
        with Image.open(ruta) as img:
            self.assertEqual(img.size, (1200, 800))
            # La tarjetita blanca de la esquina superior derecha:
            # un punto dentro de ella y fuera de los logos es blanco.
            pixel = img.convert("RGB").getpixel((1050, 126))
            self.assertTrue(all(c > 240 for c in pixel), pixel)
        os.remove(ruta)

    def test_genera_png_sin_logos(self):
        # Sin archivos de logo (ruta inexistente), la tarjeta se
        # genera igual.
        ruta = "/tmp/tarjeta_test_sin_logos.png"
        if os.path.exists(ruta):
            os.remove(ruta)
        resultado = generar_tarjeta_diaria(
            _datos_ejemplo(), ruta,
            rutas_logos=["/tmp/no_existe_logo.png"])
        self.assertEqual(resultado, ruta)
        self.assertTrue(os.path.exists(ruta))
        os.remove(ruta)

    # Geometría del rediseño v2 (panel 372x470, foto 352x276):
    # panel 0 en x0=24, foto en (34, 212)
    _X_FOTO, _Y_FOTO = 34, 212
    _ANCHO_FOTO, _ALTO_FOTO = 352, 276

    def test_foto_protagonista_visible(self):
        # v2: la foto ya no se oscurece con blend 0.55; el centro de
        # la foto (sin degradado) es casi igual a la foto original.
        # El fixture de la mañana usa lluvia.jpg (código 61).
        ruta = "/tmp/tarjeta_test_foto.png"
        if os.path.exists(ruta):
            os.remove(ruta)
        generar_tarjeta_diaria(_datos_ejemplo(), ruta)
        with Image.open(ruta) as img:
            pixel = img.convert("RGB").getpixel((210, 344))
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "assets", "fondos", "lluvia.jpg")
        with Image.open(base) as foto:
            # Recorte centrado a 352x276: escala 0.46, sobran 8 px a
            # cada lado; el punto (210, 344) cae en (400, 287)
            esperado = foto.convert("RGB").getpixel((400, 287))
        for real, exp in zip(pixel, esperado):
            self.assertLess(abs(real - exp), 50, (pixel, esperado))
        os.remove(ruta)

    def test_franja_etiqueta_oscura_al_pie_de_la_foto(self):
        # v2: la etiqueta ya no es pastilla de color, es franja oscura
        # translúcida al pie de la foto: el rincón inferior derecho
        # de la foto (lejos del texto) queda oscuro.
        ruta = "/tmp/tarjeta_test_franja.png"
        if os.path.exists(ruta):
            os.remove(ruta)
        generar_tarjeta_diaria(_datos_ejemplo(), ruta)
        with Image.open(ruta) as img:
            pixel = img.convert("RGB").getpixel(
                (self._X_FOTO + self._ANCHO_FOTO - 20,
                 self._Y_FOTO + self._ALTO_FOTO - 8))
        self.assertTrue(all(c < 110 for c in pixel), pixel)
        os.remove(ruta)

    def test_confianza_mas_fina(self):
        # v2: los segmentos de confianza miden 18 px de alto (antes
        # 26): justo debajo de ellos (y=680) ya se ve el fondo.
        ruta = "/tmp/tarjeta_test_confianza.png"
        if os.path.exists(ruta):
            os.remove(ruta)
        generar_tarjeta_diaria(_datos_ejemplo(), ruta)
        with Image.open(ruta) as img:
            pixel = img.convert("RGB").getpixel((600, 680))
        self.assertEqual(pixel, (11, 21, 38), pixel)
        os.remove(ruta)

    def test_luna_en_noche_despejada(self):
        # v2: de noche y despejado el encabezado lleva una luna
        # creciente dibujada, no el glifo de sol.
        datos = _datos_ejemplo()
        for h in range(24):
            datos['hourly']['weather_code'][h] = 0
            datos['hourly']['precipitation_probability'][h] = 0
            datos['hourly']['cloud_cover'][h] = 10
        ruta = "/tmp/tarjeta_test_luna.png"
        if os.path.exists(ruta):
            os.remove(ruta)
        generar_tarjeta_diaria(datos, ruta)
        with Image.open(ruta) as img:
            # Panel de noche: x0=804, luna centrada en ~(826, 187);
            # el punto (828, 190) cae en la parte clara de la luna.
            pixel = img.convert("RGB").getpixel((828, 190))
        self.assertTrue(all(c > 200 for c in pixel), pixel)
        os.remove(ruta)


def _bloque_base(**cambios):
    """Bloque sintético con valores por defecto (día despejado)."""
    bloque = {
        'nombre': 'POR LA MAÑANA',
        'codigo': 0,
        'prob_max': 0,
        'temp_max': 25.0,
        'temp_media': 24.0,
        'viento_max': 10.0,
        'nubosidad_media': 30,
        'lluvia_7d': 5.0,
    }
    bloque.update(cambios)
    return bloque


class TestFondos(unittest.TestCase):
    """Tests para la selección de la foto de fondo por condición."""

    def test_todas_las_fotos_existen(self):
        esperadas = {
            'despejado.jpg', 'soleado.jpg', 'nublado.jpg', 'chubascos.jpg',
            'tormenta.jpg', 'viento.jpg', 'calor.jpg', 'calor_extremo.jpg',
            'sequia.jpg', 'frente_frio.jpg', 'niebla.jpg', 'llovizna.jpg',
            'lluvia.jpg', 'noche_despejado.jpg',
            'noche_nublado.jpg', 'noche_chubascos.jpg', 'noche_tormenta.jpg',
            'noche_frente_frio.jpg', 'noche_niebla.jpg',
        }
        presentes = set(os.listdir(DIR_FONDOS))
        self.assertTrue(esperadas <= presentes,
                        f"Faltan fotos: {esperadas - presentes}")

    def test_condiciones_dia(self):
        casos = [
            ({}, 'despejado.jpg'),
            ({'codigo': 95}, 'tormenta.jpg'),
            ({'codigo': 45}, 'niebla.jpg'),
            ({'codigo': 48}, 'niebla.jpg'),
            ({'codigo': 51}, 'llovizna.jpg'),
            ({'codigo': 55}, 'llovizna.jpg'),
            ({'codigo': 61}, 'lluvia.jpg'),
            ({'codigo': 65}, 'lluvia.jpg'),
            ({'viento_max': 55.0}, 'frente_frio.jpg'),
            ({'temp_max': 41.0}, 'calor_extremo.jpg'),
            ({'prob_max': 80}, 'chubascos.jpg'),
            ({'lluvia_7d': 0.5, 'temp_max': 34.0}, 'sequia.jpg'),
            ({'temp_max': 36.0}, 'calor.jpg'),
            ({'viento_max': 35.0}, 'viento.jpg'),
            ({'nubosidad_media': 90}, 'nublado.jpg'),
            ({'temp_media': 29.0, 'nubosidad_media': 20}, 'soleado.jpg'),
        ]
        for cambios, esperado in casos:
            with self.subTest(cambios=cambios):
                ruta = seleccionar_fondo(_bloque_base(**cambios))
                self.assertIsNotNone(ruta, f"sin foto para {cambios}")
                self.assertTrue(ruta.endswith(esperado), ruta)

    def test_variantes_noche(self):
        casos = [
            ({}, 'noche_despejado.jpg'),
            ({'prob_max': 80}, 'noche_chubascos.jpg'),
            ({'codigo': 95}, 'noche_tormenta.jpg'),
            ({'codigo': 45}, 'noche_niebla.jpg'),
            # Llovizna y lluvia no tienen foto nocturna propia: de
            # noche usan la de chubascos nocturnos (auditoría 28 dic:
            # la web pedía noche_lluvia.jpg, que no existe -> 404)
            ({'codigo': 51}, 'noche_chubascos.jpg'),
            ({'codigo': 61}, 'noche_chubascos.jpg'),
            ({'viento_max': 55.0}, 'noche_frente_frio.jpg'),
            ({'temp_max': 36.0}, 'noche_despejado.jpg'),
        ]
        for cambios, esperado in casos:
            with self.subTest(cambios=cambios):
                bloque = _bloque_base(nombre='NOCHE', **cambios)
                ruta = seleccionar_fondo(bloque)
                self.assertIsNotNone(ruta, f"sin foto para {cambios}")
                self.assertTrue(ruta.endswith(esperado), ruta)

    def test_sin_foto_no_falla(self):
        original = tarjeta_mod.DIR_FONDOS
        tarjeta_mod.DIR_FONDOS = "/tmp/no-existe-fondos"
        try:
            self.assertIsNone(seleccionar_fondo(_bloque_base()))
            self.assertIsNone(
                seleccionar_fondo(_bloque_base(codigo=45)))
        finally:
            tarjeta_mod.DIR_FONDOS = original


class TestEtiquetaCoherente(unittest.TestCase):
    """La etiqueta del panel y la foto describen la misma condición.

    Antes la etiqueta medía la nubosidad con otros umbrales que la
    foto (70/40/20 frente a 75), así que la tarde decía MEDIO NUBLADO
    sobre una foto casi despejada. Ahora ambas salen de la misma
    condición (formato.condicion_bloque).
    """

    def test_etiqueta_por_codigo_wmo(self):
        casos = [
            (45, "NIEBLA"),
            (48, "NIEBLA"),
            (51, "LLOVIZNA"),
            (55, "LLOVIZNA"),
            (61, "LLUVIA"),
            (65, "LLUVIA"),
        ]
        for codigo, esperado in casos:
            with self.subTest(codigo=codigo):
                self.assertEqual(
                    etiqueta_bloque(_bloque_base(codigo=codigo)), esperado)

    def test_etiqueta_y_foto_coinciden(self):
        # (cambios al bloque, foto esperada, etiqueta esperada)
        casos = [
            ({}, 'despejado.jpg', "DESPEJADO"),
            ({'codigo': 95}, 'tormenta.jpg', "TORMENTA"),
            ({'codigo': 45}, 'niebla.jpg', "NIEBLA"),
            ({'codigo': 48}, 'niebla.jpg', "NIEBLA"),
            ({'codigo': 51}, 'llovizna.jpg', "LLOVIZNA"),
            ({'codigo': 55}, 'llovizna.jpg', "LLOVIZNA"),
            ({'codigo': 61}, 'lluvia.jpg', "LLUVIA"),
            ({'codigo': 65}, 'lluvia.jpg', "LLUVIA"),
            ({'viento_max': 55.0}, 'frente_frio.jpg', "VIENTO FUERTE"),
            ({'temp_max': 41.0}, 'calor_extremo.jpg', "CALUROSO"),
            ({'prob_max': 80}, 'chubascos.jpg', "LLUVIAS"),
            ({'prob_max': 65}, 'chubascos.jpg', "POSIBLES LLUVIAS"),
            ({'prob_max': 45}, 'chubascos.jpg', "POSIBLES LLUVIAS"),
            ({'lluvia_7d': 0.5, 'temp_max': 34.0},
             'sequia.jpg', "DESPEJADO"),
            ({'temp_max': 36.0}, 'calor.jpg', "CALUROSO"),
            ({'viento_max': 35.0}, 'viento.jpg', "VIENTO FUERTE"),
            ({'nubosidad_media': 90}, 'nublado.jpg', "NUBLADO"),
            ({'temp_media': 29.0, 'nubosidad_media': 20},
             'soleado.jpg', "DESPEJADO"),
        ]
        for cambios, foto, etiqueta in casos:
            with self.subTest(cambios=cambios):
                bloque = _bloque_base(**cambios)
                ruta = seleccionar_fondo(bloque)
                self.assertIsNotNone(ruta, f"sin foto para {cambios}")
                self.assertTrue(ruta.endswith(foto), ruta)
                self.assertEqual(etiqueta_bloque(bloque), etiqueta)

    def test_tarde_2_dic_coherente(self):
        # La tarde de hoy 2 dic: código 2, nubosidad media 58.
        # Antes decía MEDIO NUBLADO sobre la foto de despejado; ahora
        # etiqueta y foto dicen lo mismo: DESPEJADO.
        bloque = _bloque_base(
            codigo=2, prob_max=0, temp_max=27.0, temp_media=25.9,
            viento_max=11.3, nubosidad_media=58, lluvia_7d=5.0)
        ruta = seleccionar_fondo(bloque)
        self.assertTrue(ruta.endswith('nublado.jpg'), ruta)
        self.assertEqual(etiqueta_bloque(bloque), "PARCIALMENTE NUBLADO")

    def test_manana_2_dic_niebla(self):
        # La mañana de hoy 2 dic: niebla real (código 45).
        bloque = _bloque_base(
            codigo=45, prob_max=0, temp_max=22.3, temp_media=17.0,
            viento_max=5.0, nubosidad_media=90, lluvia_7d=5.0)
        ruta = seleccionar_fondo(bloque)
        self.assertTrue(ruta.endswith('niebla.jpg'), ruta)
        self.assertEqual(etiqueta_bloque(bloque), "NIEBLA")

    def test_lluvia_fuerte_y_norte_siguen_igual(self):
        # Las ramas de lluvia fuerte y norte no cambian: la etiqueta
        # sigue avisando lo importante aunque la foto sea otra.
        self.assertEqual(
            etiqueta_bloque(_bloque_base(
                codigo=80, prob_max=90, lluvia_mm=12.0)),
            "LLUVIAS FUERTES")
        self.assertEqual(
            etiqueta_bloque(_bloque_base(
                viento_dir="NORTE", viento_max=45.0)),
            "NORTE FUERTE")
        self.assertEqual(
            etiqueta_bloque(_bloque_base(
                viento_dir="NORTE", viento_max=25.0)),
            "NORTE MODERADO")


class TestCuentaRegresiva(unittest.TestCase):
    """Tests para el contador de días a festividades."""

    def test_fechas(self):
        casos = [
            (date(2026, 10, 15), "Faltan 16 días para Halloween"),
            (date(2026, 10, 31), "¡Hoy es Halloween!"),
            (date(2026, 10, 2), "Faltan 29 días para Halloween"),
            (date(2026, 11, 1), "Hoy es Día de Muertos"),
            (date(2026, 11, 2), "Hoy es Día de Muertos"),
            (date(2026, 12, 10), "Faltan 15 días para Navidad"),
            (date(2026, 12, 25), "¡Hoy es Navidad!"),
            (date(2026, 12, 28), "Faltan 4 días para Año Nuevo"),
            (date(2027, 1, 1), "¡Hoy es Año Nuevo!"),
            (date(2026, 12, 24), "Falta 1 día para Navidad"),
        ]
        for fecha, esperado in casos:
            with self.subTest(fecha=fecha):
                self.assertEqual(texto_cuenta_regresiva(fecha), esperado)

    def test_fuera_de_temporada(self):
        self.assertIsNone(texto_cuenta_regresiva(date(2026, 6, 15)))
        self.assertIsNone(texto_cuenta_regresiva(date(2026, 11, 24)))
        self.assertIsNone(texto_cuenta_regresiva(date(2026, 9, 30)))


class TestMensajeCompleto(unittest.TestCase):
    """El reporte de texto no debe morir por un campo opcional faltante."""

    def test_con_amanecer(self):
        from src.formato import generar_mensaje_completo
        mensaje = generar_mensaje_completo(_datos_ejemplo(), [], [])
        self.assertIsNotNone(mensaje)
        self.assertIn("Amanecer: 06:30", mensaje)
        self.assertIn("MONITOREO PROTECCIÓN CIVIL TEMPOAL", mensaje)

    def test_sin_amanecer_sigue_generando(self):
        # Regresión: antes, si faltaban sunrise/sunset, todo el reporte
        # fallaba y main.py terminaba sin enviar nada
        from src.formato import generar_mensaje_completo
        datos = _datos_ejemplo()
        del datos['daily']['sunrise']
        del datos['daily']['sunset']
        mensaje = generar_mensaje_completo(datos, [], [])
        self.assertIsNotNone(mensaje)
        self.assertNotIn("Amanecer:", mensaje)
        self.assertIn("MONITOREO PROTECCIÓN CIVIL TEMPOAL", mensaje)

    def test_trae_resumen_ejecutivo_y_horario(self):
        # El texto trae el resumen ejecutivo de siempre: condiciones
        # actuales con viento, pronóstico horario con las temperaturas
        # y el viento a lo largo del día, próximos 3 días y
        # estadísticas de la semana, más el resumen decisivo del día.
        from src.formato import generar_mensaje_completo
        mensaje = generar_mensaje_completo(_datos_ejemplo(), [], [])
        self.assertIsNotNone(mensaje)
        for seccion in ("RESUMEN EJECUTIVO", "CONDICIONES ACTUALES",
                        "PRONÓSTICO HORARIO", "PRÓXIMOS 3 DÍAS",
                        "ESTADÍSTICAS SEMANALES", "Hoy en Tempoal:"):
            self.assertIn(seccion, mensaje)
        self.assertIn("Viento:", mensaje)

    def test_resumen_ejecutivo_trae_mm_de_hoy(self):
        # El ejecutivo trae el total de lluvia esperada hoy en mm,
        # no solo la probabilidad: el fixture trae 5.0 mm.
        from src.formato import generar_mensaje_completo
        mensaje = generar_mensaje_completo(_datos_ejemplo(), [], [])
        self.assertIn("Lluvia esperada hoy: 5 mm", mensaje)

    def test_resumen_ejecutivo_dia_seco_trae_cero_mm(self):
        from src.formato import generar_resumen_ejecutivo
        resumen = generar_resumen_ejecutivo(
            {'temperatura': 25.0},
            {'temperature_2m_max': [28.0],
             'temperature_2m_min': [20.0],
             'precipitation_sum': [0.0],
             'precipitation_probability_max': [10]})
        self.assertIn("Día seco", resumen)
        self.assertIn("Lluvia esperada hoy: 0 mm", resumen)

    def test_no_repite_los_bloques_del_caption(self):
        # Los 3 bloques ya van en el caption de la tarjeta; el texto
        # no los repite (antes el canal mostraba lo mismo dos veces).
        from src.formato import generar_mensaje_completo
        mensaje = generar_mensaje_completo(_datos_ejemplo(), [], [])
        self.assertIsNotNone(mensaje)
        for vineta in ("POR LA MAÑANA (06–12 h):",
                       "TARDE (12–18 h):", "NOCHE (18–00 h):"):
            self.assertNotIn(vineta, mensaje)


class TestDecoracionDiciembre(unittest.TestCase):
    """La decoración navideña se dibuja sin errores."""

    def test_esferas(self):
        img = Image.new("RGB", (1200, 800), (11, 21, 38))
        draw = ImageDraw.Draw(img)
        _dibujar_esferas_navidad(draw)  # No debe lanzar excepciones


if __name__ == '__main__':
    unittest.main()


class TestCaptionBloquesObligatorios(unittest.TestCase):
    def test_narrativa_larga_no_se_come_la_noche(self):
        narrativa = ("El frente frío número 14 está entrando hoy "
                     "con viento fuerte del norte y descenso de "
                     "temperatura. " * 12)
        caption = generar_caption_tarjeta(
            _datos_ejemplo(), narrativa_dia=narrativa)
        self.assertLessEqual(len(caption), 1000)
        for bloque in ("POR LA MAÑANA", "TARDE", "NOCHE"):
            self.assertIn(bloque, caption)
