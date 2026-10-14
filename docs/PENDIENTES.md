# Pendientes

Lista corta de mejoras y cambios pendientes que no tienen todavía su propio documento, más punteros a los que sí.

## Resuelto: aviso cuando el contexto de un tema no se puede leer

**Implementado 2026-10-05** (el hallazgo seguía abierto desde 2026-10-02 — texto original de la investigación
abajo). Ya no se descarta en silencio: `vocal_questions.old_contexts_unreadable()` detecta exactamente los mismos
temas que `old_contexts()` saltea, y cada uno aparece en «Para revisar» con la bandera `CONTEXT_UNREADABLE`
(«No se pudo leer el análisis de este tema: se muestran cues guardadas, sin tus respuestas ni la regla actual.» +
el motivo y la ruta), más un aviso global en el encabezado con la cantidad de temas afectados. Ver
`docs/REVIEW_FLAGS_HUMAN_EAR_V1.md`'s hermano de implementación y `tests/test_context_unreadable_v1.py`.

<details>
<summary>Hallazgo original (2026-10-02)</summary>

Si el contexto de un tema no se puede leer, la app lo descarta sin avisar y muestra las cues congeladas originales
como si fueran las actuales.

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

</details>

## Pendientes documentados en otros lugares

- **Límite de cues de contenido 10 → 9 + cue obligatorio en el primer beat:** diseño y simulación completos
  (2026-10-05, no implementado — pendiente de tu aprobación explícita), scratchpad de esa sesión
  (`task2_limit9/DISENO_LIMITE_9_MAS_ANCLA.md`). `docs/MELODY_V1.md`, sección «Pendiente», tiene el puntero original.
- **Melodía para temas fuera de «Prueba Melodía»:** `docs/MELODY_V1.md`.
- **Límites conocidos de «Editar cuadraturas»** (bloques poco visibles en el carril con zoom, borrador de corrimiento
  que se pierde al aplicar respuestas en un tema ya aprobado): `docs/EDIT_MODE_V1.md`.
- **Melodía: transiciones a mitad de cuadratura sin bandera** (≈3,5 % de las cuadraturas sin duda hoy, caso real:
  Adana Twins & Ocean Flor — Keep On Coming 0:31–1:18; correlación parcial del 22 % con caída de agudos/brillo —
  limitación conocida, sin acción inmediata): `docs/MELODY_MID_QUADRATURE_TRANSITION_GAP_2026-10-09.md`.
