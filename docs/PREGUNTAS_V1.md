# Preguntas V1 — Voz, Melodía y Ritmo con el mismo mecanismo (2026-10-02)

La pestaña de cada tema en «Para revisar» se llama **Preguntas** y tiene un selector **Voz / Melodía / Ritmo**.
Los tres usan el mismo mecanismo que ya tenía Voz: Sí / No / No sé por cuadratura, marcar y después «Aplicar»,
la tarjeta con el audio de la cuadratura y el impacto de cada respuesta en los cues.

## Dónde se guarda

| Tipo | Carpeta | Huella (si cambia, la respuesta queda vieja: se conserva pero no se aplica) |
|---|---|---|
| Voz | `data/vocal_answers/` (sin cambios) | puntajes de voz + grilla (`vocal_questions.fingerprint`, la de siempre) |
| Melodía | `data/melody_answers/` | evidencia de `output/melody_bars_v1/<key>.json` + grilla |
| Ritmo | `data/rhythm_answers/` | actividad rítmica + bit R vigente (regla del salto + umbral del kick) + grilla |

Mismo formato de archivo para los tres. «No sé» o sin respuesta = resultado automático.

## Orden de aplicación (`vocal_questions.cues_from_bits` / `effective_state`)

1. **Ritmo**: bit R de la regla vigente, con las respuestas de ritmo.
2. **Voz**: bit V automático, con las respuestas de voz.
3. **Regla de Melodía** (`melody_rule_v1`), con esos V y R ya corregidos: así una respuesta «no hay ritmo» hace que
   un hueco de melodía se respete como break.
4. **Respuestas de Melodía**: pisan el M que dio la regla.

Sin respuestas de Melodía ni de Ritmo, todo da exactamente lo mismo que antes (verificado byte a byte en los 204
temas y en las 545 preguntas de voz).

## Dónde se pregunta (solo donde hay duda)

- **Melodía** (solo temas con evidencia de melodía, hoy los 30 de «Prueba Melodía»): cuadraturas en una ventana de
  «Evidencia breve» o con «Posible confusión» (grave, nota fija, débil). 127 preguntas en 25 temas.
- **Ritmo** (todos los temas): cuadraturas donde R cambia «al borde» — todas las condiciones que permitieron el cambio
  (salto ≥ 0.5, distancia al umbral ≥ 0.35) pasaron por menos de 0.05 (`rhythm_jump_rule.rhythm_edges`, criterio de
  `docs/REVIEW_FLAGS_HUMAN_EAR_V1.md`). 24 cuadraturas en 20 temas (14 en 12 temas de los que hoy muestra la app).
- Una cuadratura ya respondida sigue en la lista aunque deje de ser dudosa.

«Posible filtro de kick» todavía no tiene preguntas: necesita la energía por compás de otras tres bandas.

## Al aplicar

Igual que Voz: si las cues cambian, el tema vuelve a «Para revisar» con la bandera `QUESTION_ANSWER_CHANGED`
(«Cambió por tus respuestas de melodía/ritmo»); una respuesta solo de voz sigue mostrando `VOCAL_ANSWER_CHANGED`.
Si el tema estaba aprobado sin ediciones, la aprobación se traslada sola a los cues nuevos (igual que con voz);
si no, la decisión queda vieja. Nunca se escribe en Rekordbox.

## API

- `question-list?kind=melody|rhythm` (lectura; `kind=vocal` = `vocal-list`).
- `vocal-answer`, `vocal-undo`, `vocal-batch-answer`, `vocal-batch-undo` aceptan `kind` opcional. Sin `kind`, la
  llamada de voz es la de siempre.
- «Aplicar a similares» (`vocal-siblings`) sigue siendo solo de Voz.
