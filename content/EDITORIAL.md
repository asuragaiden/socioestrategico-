# Ideas para decidir · Socio Estratégico

## Objetivo
Atraer conversaciones pertinentes con líderes y equipos de negocios en México. El blog complementa las páginas de consultoría, inteligencia en marketing, estrategia comercial y pláticas y workshops.

## Cadencia inicial
Hasta cinco notas diarias autorizadas: dos SEO, dos autoridad y una captación. Publicar directamente solo cuando cada pieza supere los controles de calidad, diferenciación y verificación. No publicar para cumplir una cuota si no existe una pregunta útil o evidencia suficiente.

## Próximas seis entregas propuestas
1. Cómo preparar un brief de consultoría con información que ya tiene tu negocio.
2. Competencia en México: cómo distinguir datos, señales e hipótesis.
3. Tu propuesta de valor: preguntas para que el equipo la explique igual.
4. Cómo diseñar un workshop de estrategia que cierre con acuerdos.
5. Qué revisar cuando las consultas no avanzan a una propuesta.
6. Del análisis a la acción: cómo priorizar iniciativas de marketing.

## Criterios editoriales
- Español de México, sin páginas duplicadas por ciudad ni repetición artificial de palabras clave.
- Una pregunta de negocio por pieza, respuesta directa, método útil y enlace a un servicio relevante.
- Ejemplos hipotéticos identificados. Casos reales solo con hechos verificados y autorización pertinente.
- Fuentes primarias para datos y hechos actuales; indicar periodo, alcance y fecha de consulta.
- Autoría inicial: Equipo editorial de Socio Estratégico (Organization). No atribuir a Miguel experiencias o revisión que no haya aportado. La ficha enlaza a su perfil real.
- Usar «pláticas y workshops». No usar «conferencias» ni «conferencista».
- No prometer rankings, ventas ni recomendaciones de motores de IA.

## Publicación
1. Incorporar la pieza que supere los controles editoriales en `content/posts.json`, con slug único, título, descripción, categoría, fecha real, servicio relacionado, llamada a la acción, cuerpo HTML y fuentes.
2. Mantener `date` como fecha original; añadir `updated` solo tras una actualización sustancial. No poner fechas futuras para simular publicación.
3. Ejecutar `python scripts/build-blog.py`, después `python scripts/optimize-public.py` y `python scripts/check-seo.py`. Genera HTML estático, índice del blog, RSS y actualiza el sitemap conservando las URLs existentes.
4. Revisar el texto, enlaces, metadatos, móvil y escritorio. Comprobar que cualquier nueva URL existe y que JSON-LD coincide con el contenido visible.
5. Publicar los archivos generados junto con la fuente. El workflow existente de GitHub Pages despliega la raíz del repositorio.

## Imágenes sociales automáticas (Facebook, LinkedIn y WhatsApp)
- Cada vez que se ejecuta `scripts/build-blog.py`, el generador `scripts/social_covers.py` crea una portada JPEG de 1200 × 630 px por artículo en `blog/og/<slug>.jpg`; también crea una para el índice del blog.
- Las páginas incorporan `og:image`, dimensiones, tipo JPEG, texto alternativo y `twitter:image`; la versión de la URL cambia cuando cambia el texto de la portada. El título, la categoría y la identidad gráfica se generan de forma determinista, por lo que no hace falta subir miniaturas manualmente.
- Para probar localmente: `python -m pip install -r requirements.txt && python scripts/build-blog.py && python scripts/optimize-public.py && python scripts/check-seo.py`.
- Al publicar, revisar la URL nueva en el [Depurador de contenido compartido de Meta](https://developers.facebook.com/tools/debug/) y pulsar **Volver a extraer** (Scrape Again) para actualizar la caché de Facebook. Los posts antiguos pueden necesitar actualizar el adjunto compartido o volver a publicarse; cambiar el HTML no actualiza necesariamente publicaciones anteriores.
- Las imágenes se generan en el despliegue de GitHub Pages, no se guardan como binarios en el repositorio. Si se necesita arte editorial personalizado en el futuro, extender el manifiesto de contenidos y conservar el respaldo por título.

## Medición
Separar audiencia por país y canal, lectura de páginas de servicio, clic a WhatsApp (`contact_intent`), consultas efectivamente recibidas y oportunidades pertinentes. Un clic no es una consulta enviada. El registro en dataLayer requiere etiquetas y eventos configurados en GTM/GA4 para aparecer en informes; no se ha verificado esa configuración. Search Console requiere acceso a la propiedad para comprobar indexación, consultas y país. No se han añadido datos de las capturas del usuario a los artículos públicos.


## Descubrimiento e indexación (flujo automático)
- El despliegue genera HTML, RSS, sitemap, las cinco publicaciones recientes de la portada y hasta cinco lecturas relacionadas en las cuatro páginas comerciales.
- Las fechas `lastmod` reflejan cambios reales de contenido, no la hora de cada despliegue.
- `scripts/check-seo.py` detiene la publicación si falta un artículo en sitemap o RSS o si las publicaciones recientes no están enlazadas desde la portada y sus servicios.
- `scripts/check-live-seo.py` revisa el sitio público después de cada despliegue: HTTP 200, redirecciones inesperadas, URL canónica, directiva index, sitemap, RSS y enlaces. Una falla externa transitoria no deshace un despliegue que ya terminó.
- El workflow `.github/workflows/seo-monitor.yml` verifica el sitio diariamente (aproximadamente a las 08:15 de CDMX, según disponibilidad de GitHub Actions). Notificaciones según la configuración del repositorio.
- Esta automatización facilita el descubrimiento: **no garantiza indexación inmediata**. La API Indexing de Google no admite artículos normales de blog como caso de uso.
- En Search Console inspecciona manualmente las URLs prioritarias pendientes y solicita indexación cuando convenga; mide periódicamente la evolución de las páginas «Descubierta: actualmente sin indexar».

## Arquitectura de descubrimiento y calidad
- Cuatro centros temáticos permanentes dentro del índice del blog: mercados y DENUE, consultoría y estrategia comercial, inteligencia en marketing, pláticas y workshops. Cada artículo sigue accesible en el índice y recibe hasta seis recomendaciones del mismo tema, más un enlace a su centro temático.
- Los artículos de mercados enlazan a la guía DENUE cuando procede. Los servicios y la portada enlazan a las guías recientes y centros pertinentes.
- No repetir intenciones de búsqueda ni simular actualizaciones: revisar el inventario completo antes de crear notas, preferir actualizar una guía existente cuando responda a la misma pregunta, e indicar fuentes y ejemplos hipotéticos. Las comprobaciones de duplicación exacta no sustituyen la revisión editorial.
