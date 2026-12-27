# Claude Code handoff — Progressive House Analyzer

Read `CODEX_CONTEXT.md` first, then `docs/CLAUDE_CODE_MIGRATION_2026-09-15.md`.
The latter is the current handoff; this file is the short operating contract.

## Safe starting position

- Repository: `C:\progressive-house-analyzer` (Windows; broad). Git history
  is real and active: 41+ commits on branch `design-v1`, ending in a
  2026-09-27 checkpoint commit taken before a general cleanup and
  modernization. `data/`, `output/`, and the `.venv*` environments are
  deliberately outside Git (`data/` is backed up separately). Preserve all
  unrelated changes and do not commit, reset, clean, or delete
  environments/outputs automatically.
- `frontend/` (React app + `frontend/devserver/` backend plugins) is the most
  actively developed part of the product, not frozen: product changes there
  are expected when the user asks for them. `src/` remains stable/frozen
  unless the user explicitly asks for a change. The original command-line
  analyzer (`main.py`, `src/features.py`, `src/visualization.py`,
  `src/frontend_export.py`) was removed on 2026-09-27; nothing in the app
  used it (it is still in Git history). Research work belongs in `scripts/`
  and `output/`.
- Never write Rekordbox `master.db` or alter Rekordbox data without explicit,
  separate approval. Prefer the read-only helpers and projection/dry-run
  artifacts.
- Do not install models, download data, or acquire large dependencies without
  explicit authorization. Do not treat an available `.venv` as validated.

## Product boundary

PHA describes a timed map; the DJ interprets it. Do not create automatic mix
recommendations, compatibility percentages, automatic mixing, or hidden final
scores. Keep source evidence, events, functional role, texture, local energy,
and global energy separate. A source stem or GM program is not musical-role
ground truth.

## Current work

None pending. The bass-swap low-end quality investigation (see below) closed
on 2026-09-15 with no productized outcome. No new investigation is open;
do not self-assign one.

## Secciones = hot cues (decisión de mate, 2026-12-10) — ENCENDIDO en la biblioteca real

- **Decisión:** las secciones van a **hot cues en pads fijos** (A=Intro, B=Build Up, C=Main, D=Build Down, E=Outro) y los
  memory cues quedan **solo para armonía**. Reemplaza la regla inicial de "no usar hot cues". No revertir.
- **Interruptor:** los hot cues se planifican y escriben solo si existe `data/section_hotcues_enabled` (o
  `PHA_SECTION_HOTCUES=1`, tests/sandbox). **Encendido en la data real el 2026-12-10** con aprobación de mate; borrar
  ese archivo lo apaga. Escribir sigue pasando solo cuando mate aprieta "Escribir en Rekordbox".
- **Reglas** (`scripts/product/section_hotcues_v1.py`, puro): comentario = nombre de la sección; letra→`Kind`: A=1,
  B=2, C=3, D=5, E=6. Cada marca va al compás 1 más cercano de donde mate la puso (nunca a la grilla de frase ni a la
  cuadratura).
- **Color = el de la cuadratura donde cae el hot cue** (decisión de mate, 2026-12-11): la misma regla que un memory cue
  (voz = rosa, Neutro = verde); sobre el límite, la cuadratura que arranca ahí. Sin casos especiales ni umbral de
  distancia: mate verificó que hot cue (cuadrado con letra) y memory cue se distinguen por forma, y que a 4 compases no
  se tapan en el XDJ-AZ. `Color=-1` y `ColorTableIndex` según `HOT_COLOR_BY_MEMORY_COLOR`.
- **Correspondencia confirmada por mate (2026-12-11):** los 8 pares memory cue / hot cue coinciden en Rekordbox y en el
  XDJ-AZ. `HOT_COLORS_CONFIRMED = True`: activo para escribir. Para volver a probar colores:
  `scripts/dev/hot_color_test_track_v1.py show|apply|remove <content_id>` (`apply`/`remove` escriben en `master.db`
  real y necesitan aprobación aparte).
- **Solo lo marcado:** una sección sin marca no recibe hot cue. Excepción decidida por mate: con las 4 transiciones
  respondidas y "Intro → Build Up" marcada, **el principio del track (primer compás) es la marca del Intro** (pad A).
- **Propiedad por ID + UUID de la foto de escritura**, nunca por texto. Un hot cue de PHA movido, reemplazado o borrado
  por mate es una **edición manual, igual que en memory cues**: el tema entero no se escribe y no se repone nada. Un pad
  que PHA nunca escribió y tiene un hot cue ajeno no se toca; el resto del tema sí se escribe. Pads F en adelante:
  invisibles para PHA.
- **Caché de cues** (`ContentCue`): las entradas de hot cues se conservan tal cual; antes un write de memory cues las
  borraba de la caché.
- **Visibilidad en el XDJ-AZ: cerrado por decisión de mate (2026-12-10), no por verificación de hardware.** Si los
  colores y marcadores están bien en Rekordbox, se dan por buenos en el equipo. No volver a pedir esa prueba.
- **Intro = primer compás 1 de la grilla**, nunca 0:00 del audio. Coincide con el primer memory cue de PHA en 189 de 201
  planes (medido 2026-12-10); en los otros 12 el primer cue está en otro lado y el Intro sigue en el compás 1.
- **Deshacer la última escritura** (botón en «Listos para escribir», `harm_write_v1.undo_recorded_write`): cada
  escritura deja `_last_write.json` junto a las fotos; deshace en una sola transacción, desde SU backup, una sola vez.
  Un tema cuyos cues de PHA se cambiaron a mano después de escribir no se toca.
- **Primera escritura real de hot cues: hecha por mate el 2026-12-10** (Babasónicos, `46876478`, con los colores
  anteriores). Verificado el 2026-12-11 en una copia de `master.db`: las 5 filas siguen idénticas (ID, UUID, posición,
  color, comentario). Con los colores nuevos, ese tema vuelve a «Listos para escribir» para recolorearse.
- **Marcas muy juntas:** al marcar a menos de 4 compases de otra marca, la pantalla pide confirmación en el momento
  (`closeMarkWarning`); no es una pregunta de Review ni un aviso que quede.
- **A futuro, fase 2 (anotado, no ahora):** con ~30-40 temas marcados por mate, evaluar un detector que proponga marcas
  en temas nuevos aprendiendo de las suyas, medido contra sus correcciones.
- **«Tomar mi cambio como la nueva marca» (construido, commit `0985676`; `harm_write_v1.take_hot_cue_changes`):** destraba un
  track frenado por un hot cue movido a mano. La posición nueva pasa a ser la marca de esa sección (Build Up, Main, Build
  Down, Outro; el Intro no, porque es el principio del track) y la fila vuelve a ser de PHA tal como está. Un cambio que no
  puede ser marca (color o nombre en el mismo lugar) hace que el hot cue pase a ser de mate: PHA deja de tocarlo. Nunca
  escribe en Rekordbox; si las posiciones nuevas quedan fuera de orden, no guarda nada. El botón aparece al abrir el track
  frenado, que figura en «Te falta a vos» (`takeableHotCues`). No aparece para un hot cue
  **borrado**: ese track sigue frenado.
- **Las secciones ya no cortan ni protegen memory cues** (`cue_plan` volvió a ser solo armonía). Siguen votando la frase
  (`section_marks_v1`, pregunta si una marca discrepa). Las 4 marcas hechas antes del 2026-12-10 (Babasónicos, `46876478`)
  habían quedado en el bloque de 8 compases: están anuladas con `needs_remark` y la pantalla pide marcarlas de nuevo.
- **Memory cues de PHA: se reconocen por ID + UUID de fila** guardados en la foto de escritura (2026-12-11), igual
  que los hot cues. Un cue de PHA movido, recoloreado, borrado o con el comentario editado es edición manual. El texto
  `^PHA [0-6][01][01]$` (`pha_cue_identity_v1`) queda solo para fotos sin IDs; borrarlo cuando no quede ninguna. No
  declarar el patrón en otro lado (hay un test).
- **Comentario del memory cue = arco armónico** (`harmonic_comment_v1`), en la notación de Rekordbox; Neutro vacío;
  «Voz» (+ arco si todo el tramo coincide). mate usa cifrado americano («Am»), valor `"1"` de la configuración
  (confirmado 2026-12-11); con otro valor se sigue escribiendo "PHA <estado>" hasta verlo en pantalla.
- **Pruebas nunca tocan datos reales:** `npm test` tiene su barrera (`frontend/tools/guard-real-data.cjs`), un test que
  importa `review_api` no habilita `data/` (`decision_origin_v1.opt_in_real_data`) y el store real rechaza
  decisiones de prueba. No correr dos suites de Python a la vez: comparten temporales.

## Do not reopen

- Global Rating is manual ★1–★5; automatic exact-star prediction is closed.
- Do not retune/reopen PAD, harmonic numeric/PAD/Chords/Lead role detection,
  CLAP semantic prompts, AudioSep-Hive PAD, AudioSep→YourMT3, transition-FX
  master presence, or the Kick+Bass presence composite.
  **Explicit, scoped exception (user authorization, 2026-10-16):** "Sistema A
  — Compatibilidad armónica" (a per-quadrature aggregate-chroma color: HPSS →
  low/mid-high band split → `chroma_cqt` + `estimate_tuning` per band →
  fit against 12 diatonic-scale templates → 6 circle-of-fifths arcs + Voice +
  Neutral) is explicitly authorized to reopen this closed area, because it is
  conceptually different from what's closed: it is an AGGREGATE "what notes
  sound together" summary, never a claim about which instrument/role plays
  them. **Still closed, unchanged by this exception:** any per-instrument or
  per-role claim (Chords, Lead, PAD, "what is playing this note"), CLAP
  prompts, AudioSep/YourMT3, transition-FX master presence, Kick+Bass
  presence. Design/simulation work for Sistema A lives in
  `scripts/research_archive/` like Ritmo/Melodía's own design phase; nothing
  is wired into the real memory-cue color pipeline without a separate,
  explicit "implementá" approval after the simulation is reviewed.
- Do not invent ON/OFF thresholds, feature fusion, functional roles, or layer
  combinations without a frozen protocol and independent validation.
- **LOW_END_QUALITY_RESEARCH: CLOSED (2026-09-15).** Bass-swap low-end
  quality/strength discovery and correction is closed. Discovery found no
  single generalizable mechanism behind "weak/broken" low-end (level/loudness
  and large drop-events did not separate WEAK vs GOOD; temporal
  instability of the 30–150 Hz band, present in both Kick and Bass stems,
  was the only descriptive separator). Two independent conservative
  correction families were blind-A/B tested on the WEAK pair: full
  low-band (30–150 Hz) dynamics helped `closure` but showed no meaningful
  difference on `coaster`; a Mid/Side low-end stereo-stabilization test on
  `coaster` (dynamics/loudness held constant, stereo metrics improved
  sharply) also showed no meaningful difference. `AUTOMATIC_BASS_CORRECTION:
  CLOSED`; `LOW_END_QUALITY_DETECTION: NOT PRODUCTIZED`; `BASS_SWAP_WEAKNESS:
  MANUAL REVIEW` — the DJ's own listening is the source of truth, not any
  metric here. Do not reopen with new correction families, per-track
  adaptive mastering, tuning of the tested parameters, a classifier, a
  threshold, or batch auto-fix. All diagnostic/correction outputs are
  preserved under `output/bass_quality_diagnostic_v1/` (including
  `correction_test_v1/` and `coaster_stereo_test_v1/`); see
  `docs/CLAUDE_CODE_MIGRATION_2026-09-15.md` for the full record.
- **HARM_CONTEXT_RESOLVE_HMM: BLIND TEST INCONCLUSO (2026-10-17).** Within the
  Sistema A exception above, a forward-backward HMM context resolver
  (`scripts/product/hmm_resolve_v1.py`, 12 tests, an external "Opus" spec used
  verbatim) resolved 15/23 real Type-B (non-adjacent circle-of-fifths tie)
  quadratures of "Test Armonía"; a separate loop-repetition grouping step was
  investigated and found NOT worth building (ceiling check: only 1 more case
  possibly recoverable, `techo_seguro=1`, in the "close with HMM + Neutro"
  range). A real 26-trial blind listening test (`scripts/product/
  blind_test_v1.py`, 12 tests, same provenance; session + audio under
  `output/blind_test_session_v1/`) gave **INCONCLUSO**: controls discriminated
  fine (6/6 decisive correct, p=0.016) but hidden-repeat consistency failed
  (1/3, needs ≥2/3) — the test did not pass its own reliability check, so it
  judges the HMM in neither direction. See
  `docs/HMM_CONTEXT_RESOLVE_BLIND_TEST_2026-10-17.md` for the full record.
  No production caller invokes `hmm_resolve_v1.resolve()`/`apply()` on real
  cues (`harmonic_compat_color_v1.py` does not import this module); no real
  cue was ever written with an HMM-resolved color, confirmed 2026-10-17. The
  `HARM_ENABLE_CONTEXT_RESOLVE` env-var flag that used to gate this is gone
  (2026-11-10, E14 cleanup — it had no reader anywhere, so it gated nothing);
  the module stays implemented and tested but wired to nothing. Do not wire
  it to a real caller, retune τ/max_gap/max_dist, or build the
  loop-repetition grouping without a new, independently-validated blind test
  (more controls and/or better repeat consistency), per the same "no frozen
  protocol, no reopening" rule as everything else in this section.
- **ARC_LOW_CONFIDENCE unification (2026-10-21, implemented, applied to the
  real 51 "Test Armonía" tracks).** `scripts/product/harmonic_compat_color_v1.
  py`'s `confidence_tier()` is now the ONLY place that classifies a band score
  as `"confident"` (colors the quadrature), `"low"` ("Tipo A", 0.05 ≤ score <
  0.10 — now forced to Neutral, same as `"none"`) or `"none"`. Before this fix,
  the real color decision only floored at 0.05 with no ceiling while a
  separate script flagged the same 0.05–0.10 range as `ARC_LOW_CONFIDENCE`
  without ever forcing it to Neutral — confirmed with real data that all 22
  affected quadratures (7 tracks) always came out colored, never Neutral, a
  genuine two-paths bug, not redundant flagging. `decide_color()` is the one
  combinator both the live pipeline and any validation/apply script must call
  — do not re-copy the if/elif/else or the 0.05/0.10 constants anywhere else
  (a same-day audit found and fixed exactly that duplication in a scratch
  apply script). Cue-count impact was measured, not assumed: 3 of the 7 tracks
  gained cues (a Tipo-A quadrature mid-run splits X X X → X Neutral X), one
  left `OVER_LIMIT` as a side effect; 0 tracks newly crossed `OVER_LIMIT`. Do
  not retune 0.05/0.10 without a new real-data measurement.
- **PHRASE_UNCERTAIN kick-anchor severity: DELETED (2026-12-22), it was never applied.** `phrase_uncertain_severity()` and
  `compute_phrase_kick_support()` (kick_anchor_review_v1) existed and were tested, but nothing in the app called them, so
  `PHRASE_UNCERTAIN` has always kept its REVIEW severity (the 4 real tracks: Julian Millán, Maze 28, London Grammar,
  Redspace/NIQLA). The 2026-10-21 measurements (93.8 % of real kick anchors land exactly on a 4-compás subdivision once the
  origin is the real shift-corrected q1 cue; the open Solee "Loslassen" indicio, beat 644, t=306.9 s, NOT confirmed by ear)
  stay in Git history; do not rebuild it without a new real-data measurement. Which rules are applied is the generated
  table below, never prose.

## Playlists de loops y Grilla corrida — estado real (2026-12-23)

- **Playlists de loops (carpeta «Loops» en Rekordbox, 6 playlists por color: Naranja, Amarillo, Celeste, Azul, Violeta,
  Rojo):** marcar las secciones es **obligatorio**. Un track con secciones incompletas queda **afuera** de las playlists
  (la pantalla lo cuenta como «le faltan secciones por marcar»). Hoy casi toda la biblioteca queda afuera por esto (solo
  un track tiene las secciones completas).
- **Datos de loops: los arma la app sola (2026-12-23).** Al abrir el panel (y antes de escribir), `review_api` corre
  `loop_inputs_build_v1.py` con `.venv` para todo plan nuevo, recalculado o juzgado con otro código, y guarda
  `output/loop_inputs_v1/inputs.json` (solo caché; unos segundos para toda la biblioteca). No depende de ningún script a
  mano.
- **Nunca se saca un track por falta de datos:** uno que PHA había escrito y hoy no puede juzgar (sin datos, plan
  bloqueado, secciones por marcar) queda en su playlist (`loop_playlists_api_v1.desired`). Solo lo saca la regla con datos
  al día, o que mate lo saque a mano.
- **Regla vigente de loops: familia, binaria.** La regla de **mitades** (`loop_halves_v1`) está construida y **sin
  aplicar**: falló la validación (57 % de contradicciones contra un criterio de < 10 %). No reabrir sin una validación nueva.
- **Grilla corrida (`GRID_OFFSET`, `grid_offset_review_v1`):** **aplicada en el código**, pero **no retrostampada** en la
  biblioteca actual a propósito (se va a reemplazar): no correr un lote sobre los 203 planes para esto. Desde el
  rediseño de Preparar, un track de la biblioteca actual se recalcula al abrirlo, y ahí le aparece el flag si
  corresponde. Se arregla en Rekordbox, nunca desde PHA.

## Planes de tracks nuevos

`harmPlanPoller` calcula los planes que faltan, **también de tracks agregados a mano en Rekordbox** (los pide con
`harm_plan_new_v1.py --list` cada vez que termina un análisis), **varios a la vez** (hasta 4, dejando un núcleo libre y
según la memoria libre medida; el de fondo en prioridad baja). La mitad que lee el audio (`harm_library_batch_v1.py
--warm`) corre sin candado y solo llena la caché; el plan se arma después, con candado. El mismo resultado de a uno o de a
varios. El track que se abre pasa primero; si ya se está calculando no arranca otro. Uno que espera la grilla o falla la
corrida va al final de la fila. Un candado de una corrida cortada (proceso muerto) se libera solo
(`harm_write_v1.acquire_lock`). Un track **olvidado** que sigue en Rekordbox aparece en «Sin analizar» y analizarlo no lo
trae de vuelta (sin cambiar). Un plan «desactualizado» **se recalcula solo** (decisión de mate, rediseño de Preparar): al
abrir el track, ese primero; la música nueva, además, de fondo. La biblioteca actual, solo al abrir. Mientras tanto no se
muestran sus preguntas ni sus conteos, y nunca escribe en Rekordbox por su cuenta: si cambió algo visible respecto de lo
escrito, vuelve a «Listos para escribir».

**Marcar no espera al cálculo:** un track sin marcar abre directo en Secciones (con onda, grilla y audio alcanza). Guardar
antes de que PHA termine no recalcula en el pedido: el plan se arma cuando termina y ahí aparecen las dudas.

**La grilla se revisa antes de escribir:** el escritor rechaza por su cuenta un plan sin `grid_offset_review` o con la
grilla corrida (salvo «Dejarla así» para esa grilla); una que no se puede medir sí se escribe. Dónde están los bombos
depende solo del audio (se busca una vez y se guarda); compararlos con la grilla es inmediato. Al corregir la grilla, las
marcas quedan en su compás; si alguna cambiaría de compás, se pide marcarla de nuevo.

## Preparar (rediseño aprobado por mate)

Pasos de cada track: Analizado → Secciones → Dudas → Escrito (`frontend/src/prepare/steps.ts`, la única función que dice
qué falta; la usan lista, detalle y contadores). **Las secciones son obligatorias antes de escribir.** La pregunta de frase
solo aparece después de las secciones y solo si las marcas no coinciden. «Voz pegada a voz segura = voz sin preguntar»:
**no aplicar**. No hay pregunta de conflicto de cue (el borrado de mate gana y queda en «Qué decidió PHA») ni «Revisar
escuchando». Las waveforms (`CDJWaveform`, `CDJOverview`) no se tocan.

## Escritor nuevo (punto 5): en uso desde el 2026-12-27 (OK de mate), el anterior todavía no se borra

`scripts/product/harm_write_v2.py` escribe y deshace con una sola lectura de Rekordbox, bloqueado para otros hasta
confirmar, y relee la base entera. **Volver al anterior** (`harm_write_v1`): crear `data/usar_escritor_anterior` (con o
sin `.txt`), o `PHA_NEW_WRITER=0`. **No borrar el anterior hasta que mate confirme que su prueba de un track salió bien
en Rekordbox**; después se borran su camino, los dos repasos previos y el interruptor. Hasta esa prueba mate no escribe
más de un track. Fallas provocadas y qué revisión cubre cada una: `docs/PUNTO_5_ESCRITOR_NUEVO_2026-12-26.md`.

## Reglas activas

<!-- REGLAS-ACTIVAS:BEGIN (generated from scripts/product/active_rules_v1.py by scripts/dev/rules_claude_md_v1.py; do not edit by hand) -->

Status: **aplicada** = a real entry point reaches it; **sin conectar** = built and tested, nothing in the app calls it (wire it or delete it is mate's decision); **construida, sin pantalla** = used only by a read-only report.

| Rule | Kind | Function | Called by | Test | Status |
|---|---|---|---|---|---|
| Colour of a quadrature | regla | `harmonic_compat_color_v1:decide_color` | `build_harm_plan_v1:color_and_vocal` | `tests/test_build_harm_plan_v1.py` | **aplicada** |
| Arc confidence (ARC_LOW_CONFIDENCE) | regla | `harmonic_compat_color_v1:confidence_tier` | `harmonic_compat_color_v1:_fit_arcs` | `tests/test_harmonic_compat_color_v1.py` | **aplicada** |
| Memory cue comment (harmonic arc) | regla | `harmonic_comment_v1:comment_for` | `harm_write_v1:_cues_from_projected` | `tests/test_harmonic_comment_v1.py` | **aplicada** |
| Cues within the limit (compression) | regla | `cue_plan_adapter_v1:compress_harm_quadratures` | `build_harm_plan_v1:_compress_if_over_limit` | `tests/test_cue_plan_adapter_v1.py` | **aplicada** |
| Cue plan: exact cost ties | regla | `cue_plan_v1:plan_cues` | `cue_plan_adapter_v1:compress_harm_quadratures` | `tests/test_cue_plan_tiebreak_v1.py` | **aplicada** |
| Old voice answer vs. detector | regla | `vocal_conflict_policy_v1:legacy_resolution` | `build_harm_plan_v1:color_and_vocal` | `tests/test_vocal_conflict_policy_v1.py` | **aplicada** |
| Question about a conflicting old voice answer | pregunta | `vocal_conflict_policy_v1:policy_a_question` | — | `tests/test_vocal_conflict_policy_v1.py` | **sin conectar** |
| Replacement of an old voice answer | regla | `vocal_conflict_policy_v1:policy_b_replacement` | — | `tests/test_vocal_conflict_policy_v1.py` | **sin conectar** |
| Section marks vote the phrase | regla | `section_marks_v1:phrase_vote` | `build_harm_plan_v1:section_phrase_vote` | `tests/test_build_harm_plan_v1.py` | **aplicada** |
| Section hot cues (pads A-E) | regla | `section_hotcues_v1:plan_pads_on_grid` | `harm_write_v1:take_hot_cue_changes` | `tests/test_section_hotcues_v1.py` | **aplicada** |
| What a write does to the pads | regla | `section_hotcues_v1:pad_actions` | `harm_write_v1:plan_track_hot_cues` | `tests/test_section_hotcues_v1.py` | **aplicada** |
| PHA hot cue touched by hand | bandera | `section_hotcues_v1:hand_changes` | `harm_review_v1:track_entry` | `tests/test_section_hotcues_v1.py` | **aplicada** |
| Manual hot cue edit | bandera | `section_hotcues_v1:manual_edits` | `rekordbox_adapter_v1:detect_manual_edit` | `tests/test_section_hotcues_v1.py` | **aplicada** |
| Review flags | bandera | `review_flags:compute_flags` | `harm_review_v1:track_entry` | `tests/test_context_unreadable_v1.py` | **aplicada** |
| Rekordbox grid offset (measured in the plan) | bandera | `grid_offset_review_v1:review_track` | `build_harm_plan_v1:grid_offset_review` | `tests/test_grid_offset_review_v1.py` | **aplicada** |
| Question: grid shifted, fix it in Rekordbox | pregunta | `review_questions_v1:open_grid_questions` | `review_questions_v1:open_dudas_questions` | `tests/test_review_questions_v1.py` | **aplicada** |
| Unconfirmed kick anchor | bandera | `kick_anchor_review_v1:compute_kick_anchor_unconfirmed` | — | — (no direct test) | **sin conectar** |
| Rhythm jumps (edges) | bandera | `rhythm_jump_rule:rhythm_edges` | — | `tests/test_preguntas_v1.py` | **sin conectar** |
| Harmonic context resolver (HMM) | regla | `hmm_resolve_v1:resolve` | — | `tests/test_hmm_resolve_v1.py` | **sin conectar** |
| Repeated-loop grouping | regla | `loop_repetition_grouping_v1:resolve_type_b_by_loop_evidence` | — | — (no direct test) | **sin conectar** |
| Loop inputs per quadrature | regla | `loop_inputs_v1:quadrature_inputs` | `loop_inputs_build_v1:track_inputs` | `tests/test_loop_inputs_v1.py` | **aplicada** |
| Loop halves rule (prepared, not applied) | regla | `loop_halves_v1:classify` | `loop_playlists_halves_v1:judge` | `tests/test_loop_halves_v1.py` | **construida, sin pantalla** |
| Loop playlists by colour | regla | `loop_playlists_v1:build_playlists_detail` | `loop_playlists_api_v1:desired` | `tests/test_loop_playlists_v1.py` | **aplicada** |
| Loop playlists: missing data never takes a track out | regla | `loop_playlists_api_v1:desired` | `review_api:cmd_loop_playlists_write` | `tests/test_loop_playlists_api_v1.py` | **aplicada** |
| Loop playlists: pins and exclusions by hand | regla | `loop_playlists_decisions_v1:manual_map` | `loop_playlists_api_v1:desired` | `tests/test_loop_playlists_decisions_v1.py` | **aplicada** |
| Loop playlists: write to Rekordbox | regla | `loop_playlists_write_v1:write` | `review_api:cmd_loop_playlists_write` | `tests/test_loop_playlists_write_v1.py` | **aplicada** |

<!-- REGLAS-ACTIVAS:END -->

## Key facts

- Timing axis: LF Clock V1 plus Anchor V2 global phase correction; V1 fallback
  is intentional. Do not tune Beat-1.
- V1 evidence stays continuous: Vocal, Melody, broad Rhythm/Low-end, and
  Harmonic-background evidence. Only Vocal is relatively strong semantic
  evidence; none of this proves a musical role.
- H/V/R Memory Cue work is projection-only. First run is implicit; a later
  `000` is GREEN (total drop); Vocal-bit boundaries are protected. The current
  10-cue overflow in `M.O.S. & Michael Simon — Without You` is intentionally
  unresolved, with no Rekordbox write.

## First commands / verification

Use the repository's intended Python environment only after checking its
interpreter works in the current shell. Run targeted tests before broad ones,
especially:

```powershell
python -m unittest tests.test_memory_cue_projection_vocal_protection -v
python -m unittest discover -s tests -v
```

If an environment cannot execute, report that fact rather than repairing or
reinstalling it without approval. See the migration document for exact scripts,
outputs, current test status, and handoff chronology.
