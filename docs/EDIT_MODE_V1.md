# Editar cuadraturas V1 (2026-10-03)

Modo de la pantalla Review (pestaña «Corregir cues») para ver y corregir un tema cuadratura por cuadratura.
Todo lo que hace es **borrador local**: nada se escribe en Rekordbox, no se recalcula ningún análisis y Anchor V2
no interviene.

## Qué hace

- **Botón «Editar cuadraturas»**, en la fila del reproductor (junto a «CUE» y «Escuchar completo»). Mientras está
  activo, los dos carriles dejan de mover el reproductor (para eso queda la barra del reproductor) y muestran un
  bloque de color por **cuadratura** (no por sección).
- **Toque en un bloque:** abre un popup con los 8 colores de la paleta del tema y un mini-reproductor de esa
  cuadratura. El color elegido se traduce a sus 3 bits y queda **marcado** como respuestas de «Preguntas» (voz,
  melodía, ritmo): una por cada bit que cambia. Se aplica con el mismo botón global «Aplicar N respuestas».
  - En un tema con Melodía V1, si cambian la voz o el ritmo también se fija el bit de melodía al color elegido (la
    regla de melodía mira la voz y el ritmo).
  - En un tema sin melodía calculada (H/V/R) la armonía no tiene respuesta: los 4 colores que la cambiarían quedan
    deshabilitados.
  - Dos cuadraturas vecinas que quedan con los mismos bits son una sola sección: el cue entre ellas desaparece solo
    (`vocal_rule_v2_dryrun_v1.state_runs`).
- **Mantener apretado y arrastrar:** corre TODA la grilla del tema, de a pulsos. Es el mismo borrador de decisión que
  editan los botones de fase y corrimiento (fase, corrimiento en pulsos, corrimiento en compases). Mientras se
  arrastra se ve la etiqueta «+N pulsos · compás X · pulso Y → compás X · pulso Y», los bloques y cues en su lugar
  nuevo y los originales tenues, sin llamar al backend. Al soltar se aplica el borrador y se pide la vista previa real.
  Los cues fijados a mano («Marcar acento aquí») no se mueven.
- **Velocidad x1 → x1.5 → x2** en todos los reproductores (Review, Preguntas, el popup y Discover). La velocidad
  vive fuera de los componentes (`frontend/src/app/playbackRate.ts`): no vuelve a x1 al cambiar de pregunta o cue.
  Al recargar la página empieza en x1.

## Correr la grilla N pulsos: cómo se arma la decisión

`shiftGridDraft` (`frontend/src/prepare/editModeLogic.ts`) busca la decisión cuyo resultado deja cada cue movible
exactamente N pulsos después de donde está, y la comprueba con una copia exacta de la regla del backend
(`placeWithDecision` = `rekordbox_sync._decide_with_decision`).

1. Primero prueba la composición simple: fase `(fase + N) mod 4`, N sumado al corrimiento en pulsos, y los múltiplos
   de 4 pasados a compases.
2. Esa composición no siempre es exacta: sin ninguna corrección previa los cues salen de la regla automática (no de
   esos campos), y un cue a 2 pulsos exactos de dos inicios de compás se decide por el redondeo en milisegundos de
   la grilla. En esos casos usa otra combinación de los mismos tres campos que sí sea exacta.
3. Si ninguna combinación global es exacta (los cues no están todos a la misma distancia del análisis: un empate
   resuelto distinto cue por cue), corrige de a uno los cues que quedan a compases enteros de diferencia, con el campo
   que ya existía («mover este cue N compases»).
4. Si un cue quedaría fuera de la grilla o encima de otro, no se mueve nada y la etiqueta lo dice.

Test obligatorio: `tests/test_edit_mode_v1.py` compila esa lógica, la corre con node y compara contra
`rekordbox_sync.decide_track` (grillas sintéticas, con empates a 2 pulsos, y las grillas reales de
`tests/golden_cues_v1.json`).

## Backend (solo lectura)

- `preview` acepta `quadratures: true` y agrega `quadratures` (inicio y fin de cada cuadratura sobre la grilla de
  Rekordbox, bits y color actuales) y `quadratureInfo` (clave del tema en las respuestas, esquema H/V/R o M/V/R y
  sus 8 colores). Sin ese parámetro la respuesta es la de siempre; el frontend solo lo manda en modo edición.
- `scripts/rekordbox_writers/quadrature_view.py`: cada cuadratura se corre los mismos pulsos que el último cue en o
  antes de ella, así un bloque empieza donde está el cue de su sección.
- `vocal_questions.quadrature_states`: el estado final de cada cuadratura (reglas vigentes + respuestas aplicadas),
  los mismos bits de los que salen los cues.

## dj-ui

`CDJOverview` acepta `spans` (opcional), pintados detrás de la onda. Sin la prop no se dibuja nada: Mix Trainer
queda idéntico byte a byte.

## Límites conocidos

- En el carril con zoom los bloques se pintan detrás de la onda: en un tramo muy cargado casi no se ven (en el carril
  completo sí, arriba de la onda).
- En el carril completo un píxel son varios pulsos: el arrastre fino conviene hacerlo en el carril con zoom.
- Un corrimiento de grilla sin guardar se pierde si, antes de aprobarlo, se aplican respuestas en un tema que ya
  estaba aprobado sin correcciones (esa aprobación se renueva sola y el borrador vuelve a lo guardado). Conviene
  aprobar el corrimiento antes de aplicar colores, o al revés.
- Con «Escuchar completo» el reproductor ya no vuelve a 0:00 al soltar un arrastre; con el fragmento corto sigue
  centrado en el primer cue, como siempre.
