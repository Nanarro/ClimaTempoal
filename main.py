#!/usr/bin/env python3
"""
Monitor Civil Tempoal
Sistema de Monitoreo Meteorológico Automatizado

Autor: Genaro Mateos Castro
Versión: 2.0.0
"""

import sys
import os

# Agregar src al path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from src.clima import (
    obtener_datos_climaticos,
    obtener_condiciones_actuales,
    obtener_datos_ensemble,
    obtener_datos_ensemble_cumple_ariz,
    obtener_datos_ensemble_navidad,
    obtener_datos_panorama,
)
from src.cumple_ariz import (
    generar_caption_cumple_ariz,
    generar_tarjeta_cumple_ariz,
    resumir_cumple_ariz,
)
from src.alertas import analizar_riesgos_climaticos, detectar_eventos_especiales
from src.archivo_web import registrar_tarjeta_web
from src.formato import (
    generar_caption_navidad,
    generar_caption_panorama,
    generar_caption_tarjeta,
    generar_mensaje_completo,
)
from src.narrador import (
    obtener_explicacion_alertas,
    obtener_interpretacion_cumple_ariz,
    obtener_interpretacion_navidad,
    obtener_narrativa_dia,
    obtener_narrativa_semanal,
)
from src.grafica_navidad import (
    distribucion_minima_navidad,
    generar_grafica_navidad,
    temporada_navidad,
)
from src.panorama_semanal import generar_panorama_semanal
from src.tarjeta import generar_tarjeta_diaria
from src.telegram_bot import enviar_mensaje_telegram, enviar_foto_telegram, validar_configuracion_telegram
from src.vigilancia import detectar_rio, obtener_datos_rio
from src.utils import logger, obtener_hora_mexico, redactar_secretos

def ejecutar_cumple_ariz():
    """Modo especial ocasional: solo la tarjeta del cumple de Ariz.

    No envía el reporte de Protección Civil. Se activa únicamente con
    CUMPLE_ARIZ=1 (input manual del workflow), nunca en la corrida
    diaria de las 06:00.
    """
    logger.info("\n🎂 MODO ESPECIAL: cumpleaños de Ariz")
    if not validar_configuracion_telegram():
        logger.error("❌ Configuración inválida. Abortando.")
        return 1
    datos = obtener_datos_ensemble_cumple_ariz()
    resumen = resumir_cumple_ariz(datos) if datos else None
    if not resumen:
        logger.error("❌ Sin datos ensemble para el 29 de diciembre")
        return 1
    interpretacion = None
    try:
        interpretacion = obtener_interpretacion_cumple_ariz(
            resumen, groq_api_key=os.environ.get("GROQ_API_KEY"))
    except Exception as e:
        logger.warning(f"⚠️  Interpretación cumple Ariz no disponible ({redactar_secretos(e)})")
    base = os.path.dirname(__file__)
    ruta_foto = os.path.join(base, 'assets', 'cumple_ariz.jpg')
    ruta_tarjeta = generar_tarjeta_cumple_ariz(
        resumen, "tarjeta_cumple_ariz.png",
        ruta_foto=ruta_foto if os.path.exists(ruta_foto) else None)
    if not ruta_tarjeta:
        logger.error("❌ No se pudo generar la tarjeta del cumple de Ariz")
        return 1
    caption = generar_caption_cumple_ariz(resumen, interpretacion)
    if enviar_foto_telegram(ruta_tarjeta, caption):
        logger.info("✅ Tarjeta cumple Ariz enviada")
        return 0
    logger.error("❌ No se pudo enviar la tarjeta del cumple de Ariz")
    return 1


def main():
    """Función principal del sistema"""
    if os.environ.get("CUMPLE_ARIZ", "").strip().lower() in (
            "1", "true", "si", "sí", "yes"):
        sys.exit(ejecutar_cumple_ariz())
    
    logger.info("=" * 60)
    logger.info("🚀 INICIANDO MONITOR CIVIL TEMPOAL v2.0")
    logger.info("=" * 60)
    
    # 1. Validar configuración
    logger.info("\n📋 PASO 1: Validando configuración...")
    if not validar_configuracion_telegram():
        logger.error("❌ Configuración inválida. Abortando.")
        logger.error("   Configura TELEGRAM_TOKEN y TELEGRAM_CHAT_ID en GitHub Secrets")
        sys.exit(1)
    
    # 2. Obtener datos meteorológicos
    logger.info("\n📋 PASO 2: Obteniendo datos meteorológicos...")
    datos = obtener_datos_climaticos(max_reintentos=3)
    
    if not datos:
        logger.error("❌ No se pudieron obtener datos meteorológicos")
        logger.error("   El sistema se detendrá sin enviar reporte")
        sys.exit(1)
    
    # 2b. Ensemble ECMWF (opcional, best-effort: si falla, el reporte
    # sigue con los datos deterministas y la heurística de confianza)
    logger.info("\n📋 PASO 2b: Obteniendo ensemble (probabilidades reales)...")
    ensemble = None
    try:
        ensemble = obtener_datos_ensemble()
        if ensemble:
            logger.info("✅ Ensemble ECMWF recibido")
        else:
            logger.warning("⚠️  Sin ensemble, se usará la heurística de confianza")
    except Exception as e:
        logger.warning(f"⚠️  Ensemble no disponible ({redactar_secretos(e)}), se sigue sin él")

    # Llave de Groq (respaldo del narrador): si no está, el respaldo
    # se omite sin romper nada; los getters la leen también del
    # entorno, pero se pasa explícita para que el flujo sea visible.
    groq_api_key = os.environ.get("GROQ_API_KEY")

    # 2b2. Corroboración oficial SMN/CONAGUA una sola vez: aviso y
    # frente del PDF 96 h + pronóstico municipal de Tempoal. La
    # compuerta de verificación la usa en semana, día y alertas.
    corroboracion_smn = None
    try:
        from src.vigilancia import corroborar_con_smn
        corroboracion_smn = corroborar_con_smn()
        if corroboracion_smn:
            logger.info(
                "✅ SMN corroborado: frente "
                f"{corroboracion_smn.get('frente_numero')}, "
                f"aviso {corroboracion_smn.get('numero_aviso')}, "
                "municipal "
                f"{bool(corroboracion_smn.get('municipal'))}")
        else:
            logger.warning("⚠️  SMN no respondió: textos sin número "
                           "de frente")
    except Exception as e:
        logger.warning(f"⚠️  Sin corroboración SMN ({redactar_secretos(e)})")

    # 2c. Narrativa semanal con Gemini (opcional, best-effort: sin llave
    # GEMINI_API_KEY o si la llamada falla, el reporte sigue sin la
    # sección semanal y nada se rompe)
    logger.info("\n📋 PASO 2c: Narrativa semanal (Gemini, opcional)...")
    semana_narrativa = None
    try:
        semana_narrativa = obtener_narrativa_semanal(
            datos['daily'], ensemble=ensemble, groq_api_key=groq_api_key, corroboracion=corroboracion_smn)
        if semana_narrativa:
            logger.info("✅ Narrativa semanal lista")
        else:
            logger.info("   Sin narrativa semanal, el reporte sigue igual")
    except Exception as e:
        logger.warning(f"⚠️  Narrativa semanal no disponible ({redactar_secretos(e)})")
        semana_narrativa = None

    # 2d. Narrativa del día con Gemini (opcional, best-effort: sin
    # llave GEMINI_API_KEY o si la llamada falla, el caption de la
    # tarjeta queda solo con las viñetas y nada se rompe). La
    # narrativa ya no va en el texto ejecutivo: vive solo en el
    # caption de la tarjeta.
    logger.info("\n📋 PASO 2d: Narrativa del día (Gemini, opcional)...")
    narrativa_dia = None
    try:
        narrativa_dia = obtener_narrativa_dia(
            datos, ensemble=ensemble, groq_api_key=groq_api_key,
            corroboracion=corroboracion_smn)
        if narrativa_dia:
            logger.info("✅ Narrativa del día lista")
        else:
            logger.info("   Sin narrativa del día, el reporte sigue igual")
    except Exception as e:
        logger.warning(f"⚠️  Narrativa del día no disponible ({redactar_secretos(e)})")
        narrativa_dia = None

    # 3. Analizar riesgos
    logger.info("\n📋 PASO 3: Analizando riesgos meteorológicos...")
    alertas = analizar_riesgos_climaticos(datos['daily'])
    eventos = detectar_eventos_especiales(datos['hourly'])
    
    if alertas:
        logger.warning(f"⚠️  {len(alertas)} alertas detectadas")
    else:
        logger.info("✅ Sin alertas meteorológicas")
    
    if eventos:
        logger.warning(f"⚡ {len(eventos)} eventos especiales detectados")

    # 3b. Explicación de las alertas con Gemini (opcional, best-effort:
    # solo si hay alertas; si falla, el reporte sigue con las alertas
    # de siempre y nada se rompe)
    explicacion_alertas = None
    if alertas:
        logger.info("\n📋 PASO 3b: Explicación de alertas "
                    "(Gemini, opcional)...")
        try:
            explicacion_alertas = obtener_explicacion_alertas(
                alertas, groq_api_key=groq_api_key,
                datos=datos, corroboracion=corroboracion_smn)
            if explicacion_alertas:
                logger.info("✅ Explicación de alertas lista")
            else:
                logger.info("   Sin explicación, el reporte sigue igual")
        except Exception as e:
            logger.warning(f"⚠️  Explicación no disponible ({redactar_secretos(e)})")
            explicacion_alertas = None

    # 3c. Río Tempoal / inundación (best-effort: GloFAS vía
    # Open-Meteo Flood; si falla, el reporte sigue igual). El
    # caption público lo menciona en palabras simples y el dato
    # técnico (caudal) va solo en el ejecutivo de Protección Civil.
    eventos_rio = []
    try:
        datos_rio = obtener_datos_rio()
        eventos_rio = detectar_rio(
            datos_rio, datos, ahora=obtener_hora_mexico())
        if eventos_rio:
            logger.warning(
                f"🌊 Río/inundación: {eventos_rio[0]['titulo']}")
    except Exception as e:
        logger.warning(f"⚠️  Sin datos del río ({redactar_secretos(e)}), se sigue igual")
        eventos_rio = []

    # 4. Generar mensaje
    logger.info("\n📋 PASO 4: Generando reporte...")
    mensaje = generar_mensaje_completo(datos, alertas, eventos,
                                        ensemble=ensemble,
                                        semana_narrativa=semana_narrativa,
                                        explicacion_alertas=explicacion_alertas,
                                        eventos_rio=eventos_rio)
    
    if not mensaje:
        logger.error("❌ Error generando mensaje")
        sys.exit(1)
    
    logger.info(f"✅ Reporte generado ({len(mensaje)} caracteres)")

    # 4b. Generar tarjeta diaria con imagen (no bloquea el reporte de texto)
    logger.info("\n📋 PASO 4b: Generando tarjeta diaria...")
    ruta_tarjeta = None
    caption_tarjeta = None
    try:
        # Logos oficiales (PNG sin fondo) en el encabezado; si faltan,
        # cae al logo único del repo.
        base = os.path.dirname(__file__)
        rutas_logos = [
            os.path.join(base, 'assets', 'logos', 'proteccion_civil.png'),
            os.path.join(base, 'assets', 'logos', 'gobierno_municipal.png'),
        ]
        rutas_logos = [r for r in rutas_logos if os.path.exists(r)]
        ruta_logo = os.path.join(base, 'logo.png')
        ruta_tarjeta = generar_tarjeta_diaria(
            datos, "tarjeta_clima.png",
            ruta_logo=ruta_logo if os.path.exists(ruta_logo) else None,
            rutas_logos=rutas_logos or None,
            ensemble=ensemble)
        if ruta_tarjeta:
            # La narrativa diaria también va en el texto de la
            # tarjeta (mezclada con las viñetas); si Gemini falló,
            # el caption queda solo con las viñetas, como siempre.
            caption_tarjeta = generar_caption_tarjeta(
                datos, ensemble=ensemble, narrativa_dia=narrativa_dia,
                eventos_rio=eventos_rio,
                corroboracion=corroboracion_smn)
            # Sin enlace «Compártelo» en el texto público (decisión
            # de Genaro 2026-12-21: en Facebook parece sospechoso).
        else:
            logger.warning("⚠️  No se pudo generar la tarjeta, se enviará solo texto")
    except Exception as e:
        logger.warning(f"⚠️  Error generando tarjeta (se enviará solo texto): {redactar_secretos(e)}")
        ruta_tarjeta = None

    # 4c. Gráfica de Navidad (opcional, best-effort: solo en temporada
    # y solo si hay datos del ensemble GFS para el 25 de diciembre;
    # nunca bloquea el reporte)
    logger.info("\n📋 PASO 4c: Gráfica de Navidad (si es temporada)...")
    ruta_navidad = None
    distribucion_navidad = None
    interpretacion_navidad = None
    if temporada_navidad():
        try:
            datos_gfs = obtener_datos_ensemble_navidad()
            if datos_gfs:
                distribucion_navidad = distribucion_minima_navidad(
                    datos_gfs)
                if distribucion_navidad:
                    ruta_navidad = generar_grafica_navidad(
                        distribucion_navidad, "grafica_navidad.png")
            if not ruta_navidad:
                logger.warning("⚠️  Sin gráfica de Navidad, el reporte sigue igual")
        except Exception as e:
            logger.warning(f"⚠️  Gráfica de Navidad no disponible ({redactar_secretos(e)})")
        # Interpretación de la gráfica con Gemini (opcional,
        # best-effort: solo si la gráfica salió; si falla, el caption
        # queda como siempre y nada se rompe)
        if distribucion_navidad:
            logger.info("\n📋 PASO 4c2: Interpretación de Navidad "
                        "(Gemini, opcional)...")
            try:
                interpretacion_navidad = obtener_interpretacion_navidad(
                    distribucion_navidad, groq_api_key=groq_api_key)
                if interpretacion_navidad:
                    logger.info("✅ Interpretación de Navidad lista")
                else:
                    logger.info("   Sin interpretación, el caption sigue igual")
            except Exception as e:
                logger.warning(f"⚠️  Interpretación no disponible ({redactar_secretos(e)})")
                interpretacion_navidad = None
    else:
        logger.info("   Fuera de temporada, se omite")

    # 4d. Panorama semanal (opcional, best-effort: SOLO los miércoles,
    # junto al reporte diario de las 06:00; nunca bloquea el reporte)
    logger.info("\n📋 PASO 4d: Panorama semanal (solo miércoles)...")
    ruta_panorama = None
    datos_panorama = None
    if obtener_hora_mexico().weekday() == 2:
        try:
            datos_panorama = obtener_datos_panorama()
            if datos_panorama:
                ruta_panorama = generar_panorama_semanal(
                    datos_panorama, "panorama_semanal.png")
            if not ruta_panorama:
                logger.warning("⚠️  Sin panorama semanal, el reporte sigue igual")
        except Exception as e:
            logger.warning(f"⚠️  Panorama semanal no disponible ({redactar_secretos(e)})")
            ruta_panorama = None
    else:
        logger.info("   Hoy no es miércoles, se omite")

    # 5. Enviar a Telegram: primero la tarjeta con sus conclusiones y
    # después el reporte de texto completo (la tarjeta es opcional: si
    # falla su envío, el reporte de texto sigue siendo el envío principal)
    logger.info("\n📋 PASO 5: Enviando reporte a Telegram...")
    if ruta_tarjeta:
        entrada_archivo = None
        if enviar_foto_telegram(ruta_tarjeta, caption_tarjeta):
            # La web guarda solo esta tarjetita ya enviada. El workflow
            # confirma después el archivo en el repositorio; si algo
            # falla aquí, el reporte de Telegram no se ve afectado.
            if os.environ.get("ARCHIVAR_TARJETA_WEB", "").strip().lower() in (
                    "1", "true", "si", "sí", "yes"):
                try:
                    entrada_archivo = registrar_tarjeta_web(
                        ruta_tarjeta,
                        base_dir=os.path.dirname(os.path.abspath(__file__)),
                        run_id=os.environ.get("GITHUB_RUN_ID"),
                        run_number=os.environ.get("GITHUB_RUN_NUMBER"),
                        run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT"),
                    )
                except Exception as e:
                    logger.warning(
                        f"⚠️  No se pudo guardar la tarjeta para la web: {e}")
        else:
            logger.warning("⚠️  No se pudo enviar la tarjeta, continúa el texto")
        # Facebook (opcional, best-effort): la misma tarjeta y el
        # mismo caption público; sin secretos FB_PAGE_ID/FB_PAGE_TOKEN
        # se omite y si la API falla, Telegram no se ve afectado.
        try:
            from src.facebook import publicar_tarjeta_diaria
            post_id = publicar_tarjeta_diaria(
                ruta_tarjeta, caption_tarjeta,
                obtener_hora_mexico().date().isoformat(),
                base_dir=os.path.dirname(os.path.abspath(__file__)))
            # Página para compartir SIEMPRE con la tarjeta de hoy:
            # og:image con la tarjeta archivada y redirección a su
            # publicación de Facebook. Si hoy ya se había publicado
            # y el estado viejo no trae post_id (o Facebook falló),
            # post_id es False y compartir/ apunta a la página:
            # aceptable, pero nunca se republica para conseguirlo.
            # El workflow la confirma junto con la tarjeta.
            from src.compartir import actualizar_compartir_tarjeta
            actualizar_compartir_tarjeta(
                post_id or None, caption_tarjeta,
                entrada_archivo=entrada_archivo,
                fecha=obtener_hora_mexico().date().isoformat(),
                base_dir=os.path.dirname(os.path.abspath(__file__)))
        except Exception as e:
            logger.warning(f"⚠️  Facebook no disponible ({redactar_secretos(e)})")
    if ruta_navidad:
        caption_navidad = generar_caption_navidad(
            distribucion_navidad, interpretacion=interpretacion_navidad)
        if not enviar_foto_telegram(ruta_navidad, caption_navidad):
            logger.warning("⚠️  No se pudo enviar la gráfica de Navidad")
    if ruta_panorama:
        caption_panorama = generar_caption_panorama(
            datos_panorama, eventos_rio=eventos_rio)
        if not enviar_foto_telegram(ruta_panorama, caption_panorama):
            logger.warning("⚠️  No se pudo enviar el panorama semanal")
    exito = enviar_mensaje_telegram(mensaje, max_reintentos=3)
    
    # 6. Resultado final
    logger.info("\n" + "=" * 60)
    if exito:
        logger.info("✅ PROCESO COMPLETADO EXITOSAMENTE")
        logger.info("=" * 60)
        sys.exit(0)
    else:
        logger.error("❌ EL REPORTE NO PUDO SER ENVIADO")
        logger.error("=" * 60)
        sys.exit(1)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.warning("\n⚠️  Proceso interrumpido por el usuario")
        sys.exit(130)
    except Exception as e:
        # El traceback puede traer la URL con el token de Telegram
        # o la llave de Gemini dentro de una excepción de requests.
        secretos = [os.environ.get(clave) for clave in (
            "TELEGRAM_TOKEN", "GEMINI_API_KEY", "GROQ_API_KEY",
            "FB_PAGE_TOKEN")]
        logger.error("\n❌ ERROR FATAL NO MANEJADO: "
                     f"{redactar_secretos(e, *secretos)}")
        import traceback
        logger.error(redactar_secretos(traceback.format_exc(),
                                       *secretos))
        sys.exit(1)