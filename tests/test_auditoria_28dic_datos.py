"""Auditoría 28 dic: datos y superficies. Falla-antes/pasa-después."""
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
RAIZ = Path(__file__).resolve().parent.parent


def datos_dia(prob=0, viento=5, uv=1, nulos=False):
    horas = [f"2026-12-28T{h:02d}:00" for h in range(24)]
    return {
        'current': {'time': '2026-12-28T06:00', 'temperature_2m': 15.0,
                    'apparent_temperature': 14.0,
                    'relative_humidity_2m': 70, 'wind_speed_10m': 8.0,
                    'weather_code': 1},
        'hourly': {
            'time': horas,
            'temperature_2m': [15.0 + h * 0.3 for h in range(24)],
            'apparent_temperature': [14.0] * 24,
            'precipitation_probability': [None if nulos else prob] * 24,
            'precipitation': [0.0] * 24,
            'weather_code': [1] * 24,
            'wind_speed_10m': [viento] * 24,
            'wind_direction_10m': [0] * 24,
            'wind_gusts_10m': [None if nulos else viento] * 24,
            'surface_pressure': [1010] * 24,
            'cloud_cover': [20] * 24,
            'uv_index': [None if nulos else uv] * 24,
        },
        'daily': {
            'time': ['2026-12-28', '2026-12-29', '2026-12-30',
                     '2026-12-31'],
            'weather_code': [1, 1, 1, 1],
            'temperature_2m_max': [22.0, 21.0, 24.0, 25.0],
            'temperature_2m_min': [10.0, 13.0, 13.0, 14.0],
            'sunrise': ['2026-12-28T07:00'] * 4,
            'sunset': ['2026-12-28T18:00'] * 4,
            'uv_index_max': [5, 5, 5, 5],
            'precipitation_sum': [0.0, 0.0, 0.0, 0.0],
            'precipitation_probability_max': [0, 0, 0, 0],
            'wind_speed_10m_max': [10, 10, 10, 10],
            'wind_gusts_10m_max': [20, 20, 20, 20],
            'wind_direction_10m_dominant': [0, 0, 0, 0],
        },
    }


class TestEjecutivo24h(unittest.TestCase):
    def test_registro_horario_completo_24_lineas(self):
        from src.formato import generar_mensaje_completo
        msg = generar_mensaje_completo(datos_dia(), [], [])
        self.assertIsNotNone(msg)
        for h in range(24):
            self.assertIn(f"{h:02d}h|", msg)

    def test_nulos_horarios_no_tumban_ejecutivo(self):
        from src.formato import generar_mensaje_completo
        msg = generar_mensaje_completo(datos_dia(nulos=True), [], [])
        self.assertIsNotNone(msg)
        self.assertIn("00h|", msg)

    def test_telegram_parte_mensajes_largos(self):
        from src.telegram_bot import _partir_mensaje
        texto = "\n".join(f"línea {i} " + "x" * 80 for i in range(80))
        partes = _partir_mensaje(texto, limite=1000)
        self.assertGreater(len(partes), 1)
        self.assertTrue(all(len(p) <= 1000 for p in partes))
        self.assertEqual("\n".join(partes), texto)


class TestAfirmacionesPublicas(unittest.TestCase):
    def test_sin_smn_no_se_afirma_corroboracion(self):
        from src.vigilancia import texto_corroboracion
        self.assertNotIn("SMN", texto_corroboracion(None, []))
        self.assertNotIn("corroborad", texto_corroboracion(None, []))

    def test_frente_por_lluvia_sin_norte_no_inventa_viento(self):
        from src.vigilancia import detectar_eventos
        datos = datos_vigilancia(tmax_ayer=30, tmax_hoy=24,
                                 lluvia_mm=5, lluvia_prob=80,
                                 rafagas=10, dir_dom=180)
        ev = [e for e in detectar_eventos(
            datos, ahora=datetime(2026, 12, 28, 6, tzinfo=timezone.utc))
            if e['tipo'] == 'frente_frio']
        self.assertTrue(ev)
        self.assertNotIn("viento fuerte del norte", ev[0]['detalle'])

    def test_caption_navidad_lluvia_es_del_dia_25_no_de_la_noche(self):
        from src.formato import generar_caption_navidad
        dist = {'mas_probable': ('15–16°', 40), 'prob_lluvia': 80,
                'fecha': date(2026, 12, 25)}
        caption = generar_caption_navidad(dist, hoy=date(2026, 12, 20))
        self.assertNotIn("Esa noche puede llover", caption)
        self.assertIn("25", caption)

    def test_panorama_no_llama_lluvioso_a_un_dia_sin_lluvia(self):
        from src.formato import generar_caption_panorama
        from src.panorama_semanal import _texto_resumen
        dias = [{'fecha': date(2026, 12, 29) + timedelta(days=i),
                 'max': 22, 'min': 12, 'prob_lluvia': 0,
                 'viento_max': 8} for i in range(3)]
        self.assertNotIn("más lluvioso", generar_caption_panorama(
            {'dias': dias}))
        self.assertNotIn("más lluvioso", _texto_resumen(dias))


def datos_vigilancia(tmax_ayer=25, tmax_hoy=22, tmin_hoy=10,
                     lluvia_mm=0, lluvia_prob=0, rafagas=10,
                     dir_dom=0, sens_max=22, sens_min=10):
    fechas = ['2026-12-27', '2026-12-28', '2026-12-29']
    horas, codigos = [], []
    for f in fechas:
        for h in range(24):
            horas.append(f"{f}T{h:02d}:00")
            codigos.append(1)
    n = len(horas)
    return {
        'current': {'time': '2026-12-28T06:00'},
        'hourly': {
            'time': horas, 'temperature_2m': [15] * n,
            'apparent_temperature': [15] * n,
            'precipitation_probability': [lluvia_prob] * n,
            'precipitation': [0] * n, 'weather_code': codigos,
            'wind_speed_10m': [5] * n,
            'wind_direction_10m': [dir_dom] * n,
            'wind_gusts_10m': [rafagas] * n,
            'surface_pressure': [1010] * n,
            'visibility': [10000] * n, 'uv_index': [1] * n,
        },
        'daily': {
            'time': fechas, 'weather_code': [1, 1, 1],
            'temperature_2m_max': [tmax_ayer, tmax_hoy, tmax_hoy],
            'temperature_2m_min': [12, tmin_hoy, tmin_hoy],
            'apparent_temperature_max': [25, sens_max, sens_max],
            'apparent_temperature_min': [12, sens_min, sens_min],
            'uv_index_max': [5, 5, 5],
            'precipitation_sum': [0, lluvia_mm, 0],
            'precipitation_probability_max': [0, lluvia_prob, 0],
            'wind_speed_10m_max': [10, 10, 10],
            'wind_gusts_10m_max': [10, rafagas, 10],
            'wind_direction_10m_dominant': [0, dir_dom, 0],
        },
    }


class TestResilienciaNulos(unittest.TestCase):
    def test_frio_sin_tmax_no_tumba_vigilancia(self):
        from src.vigilancia import detectar_eventos
        datos = datos_vigilancia(tmin_hoy=8)
        datos['daily']['temperature_2m_max'][1] = None
        ev = detectar_eventos(
            datos, ahora=datetime(2026, 12, 28, 6, tzinfo=timezone.utc))
        self.assertTrue(any(e['tipo'] == 'frio' for e in ev))

    def test_calor_solo_sensacion_sin_tmax_no_tumba(self):
        from src.vigilancia import detectar_eventos
        datos = datos_vigilancia(sens_max=43)
        datos['daily']['temperature_2m_max'][1] = None
        ev = detectar_eventos(
            datos, ahora=datetime(2026, 12, 28, 6, tzinfo=timezone.utc))
        self.assertTrue(any(e['tipo'] == 'calor_extremo' for e in ev))

    def test_alerta_frente_muy_intenso_alcanzable(self):
        from src.alertas import analizar_riesgos_climaticos
        daily = {'time': ['2026-12-28', '2026-12-29'],
                 'temperature_2m_max': [30, 22],
                 'temperature_2m_min': [18, 12],
                 'wind_direction_10m_dominant': [180, 0],
                 'wind_gusts_10m_max': [10, 70],
                 'precipitation_sum': [0, 0], 'uv_index_max': [5, 5]}
        alertas = analizar_riesgos_climaticos(daily)
        self.assertTrue(any('MUY INTENSO' in a for a in alertas))

    def test_bloque_sin_horas_no_suma_lluvia_de_7_dias(self):
        from src.formato import resumir_bloque
        datos = datos_dia()
        datos['hourly']['temperature_2m'] = [None] * 24
        datos['hourly']['precipitation'] = [10.0] * 24
        datos['daily']['precipitation_sum'][0] = 3.0
        self.assertEqual(resumir_bloque(datos, 6, 12)['lluvia_mm'], 3.0)

    def test_ensemble_empareja_por_sufijo_no_por_posicion(self):
        from src.formato import extraer_ensemble_bloque
        horas = [f"2026-12-28T{h:02d}:00" for h in range(6, 12)]
        ens = {'hourly': {
            'time': horas,
            'temperature_2m_member01': [20] * 6,
            'temperature_2m_member02': [20] * 6,
            # falta precipitation_member01: member02 llueve
            'precipitation_member02': [1.0] * 6,
        }}
        res = extraer_ensemble_bloque(ens, 6, 12, '2026-12-28')
        self.assertEqual(res['n_miembros'], 1)
        self.assertEqual(res['prob_lluvia_ens'], 100)

    def test_huella_web_detecta_cambio_de_cielo(self):
        from src.interpretacion_web import huella_datos, \
            _huella_cambio_material
        a = datos_dia()
        b = datos_dia()
        b['daily']['weather_code'][0] = 3
        self.assertTrue(_huella_cambio_material(
            huella_datos(a), huella_datos(b)))

    def test_clima_rechaza_dia_distinto_al_actual(self):
        from src import clima
        malo = datos_dia()
        malo['daily']['time'][0] = '2026-12-27'
        resp = MagicMock()
        resp.json.return_value = malo
        resp.raise_for_status.return_value = None
        with patch.object(clima.requests, 'get', return_value=resp), \
                patch.object(clima.time, 'sleep', return_value=None):
            self.assertIsNone(clima.obtener_datos_climaticos(
                max_reintentos=2, timeout=1))


class TestSuperficies(unittest.TestCase):
    def test_foto_noche_lluvia_y_llovizna_existe(self):
        from src.tarjeta import seleccionar_fondo
        for codigo in (51, 61):
            bloque = {'nombre': 'NOCHE', 'codigo': codigo,
                      'prob_max': 80, 'temp_max': 20,
                      'temp_media': 18, 'viento_max': 5,
                      'nubosidad_media': 90, 'lluvia_7d': 10}
            ruta = seleccionar_fondo(bloque)
            self.assertIsNotNone(ruta, codigo)
            self.assertTrue(os.path.exists(ruta), ruta)
        app = (RAIZ / 'docs' / 'app.js').read_text(encoding='utf-8')
        self.assertIn("lluvia: 'noche_chubascos'", app)
        self.assertIn("llovizna: 'noche_chubascos'", app)

    def test_web_sin_tecnicismos_en_resumen_simple(self):
        app = (RAIZ / 'docs' / 'app.js').read_text(encoding='utf-8')
        inicio = app.index('function currentSummary')
        fin = app.index('function validInterpretation')
        bloque = app[inicio:fin]
        self.assertNotIn(' mm', bloque)
        self.assertNotIn('km/h', bloque)

    def test_web_alerta_se_refresca_y_hora_en_zona_tempoal(self):
        app = (RAIZ / 'docs' / 'app.js').read_text(encoding='utf-8')
        # loadAlert no solo al cargar: también en el intervalo
        intervalo = app[app.index('window.setInterval'):]
        self.assertIn('loadAlert()', intervalo[:600])
        self.assertIn("timeZone: TIME_ZONE", app[app.index(
            'async function loadAlert'):])

    def test_web_no_atribuye_resumen_a_proteccion_civil(self):
        app = (RAIZ / 'docs' / 'app.js').read_text(encoding='utf-8')
        self.assertNotIn('· Protección Civil Tempoal', app)

    def test_cache_busting_actualizado(self):
        index = (RAIZ / 'docs' / 'index.html').read_text(encoding='utf-8')
        self.assertNotIn('20261215-texto1', index)

    def test_main_pasa_corroboracion_a_semana_y_alertas(self):
        main = (RAIZ / 'main.py').read_text(encoding='utf-8')
        self.assertIn('corroboracion=corroboracion_smn', main)
        self.assertIn('datos=datos, corroboracion=corroboracion_smn',
                      main)

    def test_terminal_rechaza_marca_futura_y_direccion_nula(self):
        sys.path.insert(0, str(RAIZ / 'docs'))
        import climatempoal as term
        futura = (datetime.now(timezone.utc)
                  + timedelta(days=2)).isoformat()
        self.assertFalse(term.vigente(futura))
        self.assertEqual(term.direccion(None), '—')


if __name__ == '__main__':
    unittest.main()
