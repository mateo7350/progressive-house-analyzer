# Pendientes

Lista corta de lo que sigue abierto, con punteros a los documentos que tienen el detalle. Actualizada el 2026-12-22.
Las reglas que existen y su estado real están en la tabla «Reglas activas» de `CLAUDE.md` (generada, no a mano).

## Para que las playlists de loops tengan contenido
- Marcar las secciones de los tracks. Un track con secciones incompletas queda afuera de las playlists de loops; hoy casi
  todos quedan afuera por esto. Lo hace mate desde «Marcar secciones».

## Decisiones de mate sin tomar
- Reglas construidas y probadas que ninguna pantalla llama (conectar o borrar): conflicto de voz vieja (política A y B),
  kick anchor sin confirmar, saltos de ritmo, resolvedor HMM, agrupación por loop repetido. Ver la tabla de `CLAUDE.md`.
- Palabras en inglés de los juegos de entrenamiento (Pivot, Play, Close, decoración de CDJScreen).
- Archivo de prueba suelto: `C:\phc\gridoff\measure.py` (medición de la grilla).

## A futuro (anotado, no construido)
- Fase 2 de secciones: con ~30-40 tracks marcados por mate, evaluar un detector que proponga marcas en tracks nuevos.
- Código viejo de `review_decisions` sin lectores útiles: se borra junto con un recálculo de los planes (tocar
  `build_harm_plan_v1` deja todos los planes «desactualizados»).

## Documentados en otros lugares
- **Grilla corrida:** aplicada en el código, **no** retrostampada en la biblioteca actual a propósito (se va a
  reemplazar); se aplica a partir de la próxima biblioteca. Ver `CLAUDE.md`.
- **Límite de cues 10 → 9 + cue obligatorio en el primer beat:** diseño de 2026-10-05, nunca implementado; es de la
  época de los memory cues con secciones y hoy los memory cues son solo armonía. Antes de retomarlo, confirmarlo con mate.
- **Límites conocidos de «Editar cuadraturas»:** `docs/EDIT_MODE_V1.md`.
- **Melodía: transiciones a mitad de cuadratura sin bandera:** `docs/MELODY_MID_QUADRATURE_TRANSITION_GAP_2026-10-09.md`
  (histórico: Melodía V1 ya no es parte del producto actual, queda como registro).
