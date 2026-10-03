# Pendientes

Lista corta de mejoras y cambios pendientes que no tienen todavía su propio documento, más punteros a los que sí.
Nada de esta página está implementado.

## Advertir cuando el contexto de un tema no se puede leer (en vez de fallar en silencio)

**Hallazgo (2026-10-02).** Si el contexto de un tema no se puede leer, la app lo descarta sin avisar y muestra las
cues congeladas originales como si fueran las actuales.

- **Dónde:** `scripts/rekordbox_writers/vocal_questions.py::old_contexts` arma el contexto de cada tema de la
  librería vieja solo si encuentra su archivo de voz
  (`output/memory_cue_library_preparation_v1/full_frozen_hvr_v1/vocal/<sha256>.json`); si `is_file()` da falso,
  el tema simplemente no entra a la lista. Sin contexto, `review_api.all_plans` no aplica nada de lo que se calcula
  encima de lo guardado: ni la regla de ritmo vigente, ni las respuestas de voz/melodía/ritmo, ni Melodía V1.
  El plan queda con las cues congeladas de septiembre (H/V/R), con sus colores viejos.
- **Cómo apareció:** en la prueba visual del resaltado de cuadraturas se armaron copias de la app dentro del
  scratchpad de la sesión, una carpeta muy profunda. Ahí la ruta al archivo de voz de *Christian Hornbostel – Out
  of the Matrix* medía **269 caracteres**; Windows tiene `LongPathsEnabled = 0` (límite 260), así que Python no
  podía abrirlo. La pantalla de Review mostró 9 cues congeladas (amarillo / morado `110`) en lugar de las 12 cues
  reales M/V/R (verde / amarillo / azul / aguamarina). En `C:\progressive-house-analyzer` la misma ruta mide 165
  caracteres y todo funciona. No afectó datos ni a Rekordbox.
- **Riesgo:** cualquier causa de lectura fallida (ruta larga, archivo borrado o movido, disco desconectado,
  permisos) produce el mismo resultado: datos viejos presentados como actuales, sin ningún aviso.
- **Mejora propuesta (no implementada):** cuando un tema tiene plan pero su contexto no se pudo leer, marcarlo de
  forma visible — por ejemplo una bandera de revisión «No se pudo leer el análisis de este tema: se muestran cues
  guardadas, sin tus respuestas ni la regla actual», o un aviso global con la cantidad de temas afectados — en vez
  de descartarlo en silencio. Conviene registrar también la ruta y el motivo para poder diagnosticarlo.
- **Al probar en copias:** usar rutas cortas (por ejemplo `C:\phc\after`, `C:\phc\before`) hasta que esto exista.

## Pendientes documentados en otros lugares

- **Límite de cues de contenido 10 → 9 + cue obligatorio en el primer beat:** `docs/MELODY_V1.md`, sección
  «Pendiente».
- **Banderas «Posible filtro de kick» y su pregunta de Ritmo:** `docs/REVIEW_FLAGS_HUMAN_EAR_V1.md` y
  `docs/PREGUNTAS_V1.md`.
- **Melodía para temas fuera de «Prueba Melodía»:** `docs/MELODY_V1.md`.
- **Límites conocidos de «Editar cuadraturas»** (bloques poco visibles en el carril con zoom, borrador de corrimiento
  que se pierde al aplicar respuestas en un tema ya aprobado): `docs/EDIT_MODE_V1.md`.
