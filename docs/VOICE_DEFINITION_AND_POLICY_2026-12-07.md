# Definición oficial de "voz" y política de respuestas viejas — 2026-12-07

## Definición (decidida por mate tras escuchar 5 tramos)

> **"Voz" es algo cantado que chocaría con otra vocal en una mezcla. Los recortes cortos no cuentan.**

Texto de la pregunta de Dudas (`vocal_conflict_policy_v1.VOICE_QUESTION_TEXT`):
«¿Hay algo cantado que chocaría con otra voz? (Los recortes cortos no cuentan.)»

Origen: de 5 tramos con respuesta vieja «hay voz» y el detector en «sin voz», mate escuchó y ninguno fue «voz
sostenida» (4 «recorte corto», 1 ambiguo en el borde del umbral).

## Política (aplica a TODA respuesta de voz de la época de Vocales, en conflicto o no)

Una respuesta es "vieja" si su decisión tiene `source == "vocal_answers_migration_v1"` (todas anteriores al 2/11/2026).

| Cobertura del detector | Respuesta vieja | Resultado |
|---|---|---|
| < 0,30 | "hay voz" | **Reemplazada**: el plan usa la voz automática. Queda en `plan["human_vocal_replaced"]` con el motivo «criterio anterior a HARM; reemplazada según la muestra escuchada el 7/12». Visible como retenida, fuera de Review |
| 0,30 – 0,50 | contradice al automático | **Pregunta de voz en Dudas**, con la respuesta vieja como contexto (fecha + tramo); `plan["human_vocal_questions"]` |
| > 0,50 | "no hay voz" (inversa) | **Pregunta de voz en Dudas** |
| cualquiera | coincide con el automático | Nada |

- Zona de duda = la que Dudas ya usaba (0,40 ± `VOCAL_UNCERTAIN_MARGIN` 0,10); un test lo ata.
- Roces (< 1 s de solape con la ventana) no cuentan como conflicto.
- Mientras una pregunta está abierta, la ventana conserva el valor de la respuesta vieja (si la heredaba).
- Las respuestas dadas desde ahora en Dudas (cualquier otra `source`) siempre ganan y cierran la pregunta.
- Sin evidencia de cobertura (`real_coverage` None): comportamiento anterior.

## Dónde vive

- Política y constantes: `scripts/product/vocal_conflict_policy_v1.py` (en `HARM_CODE_FILES`).
- Decisión por ventana: `build_harm_plan_v1.color_and_vocal()`.
- Marca de respuestas viejas y consumo: `harm_library_batch_v1.human_voz_answers()` / `_mark_voz_consumption()`.
- Preguntas: `review_questions_v1.open_vocal_questions()`.
- Invariante «ningún conflicto mudo»: `decision_visibility_v1.py` (reemplazada → REPLACED, pregunta → QUESTION).

## Aplicación real (7/12/2026)

Backup `data_2026-12-07_before_voice_policy`. 72 planes recalculados, 131 re-estampados (verificado equivalente en 6 al azar).
Resultado: 210 ventanas reemplazadas (63 tracks; 166 pasaron de rosa a color armónico en 54 tracks); 61 preguntas nuevas en
31 tracks (84 preguntas de voz abiertas en total); «Con dudas» 36 → 47. Medido antes de aplicar: ningún track queda
irresoluble ni con más de 10 cues finales; 25 → 13 tracks necesitan compresión.
