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

## Secciones = hot cues (decisión de mate, 2026-12-10) — NO conectado todavía

- **Decisión:** las secciones (Intro, Build Up, Main, Build Down, Outro) van a **hot cues en los pads fijos A–E**;
  los memory cues quedan **solo para armonía**. Esto **reemplaza la regla inicial del proyecto de "no usar hot cues"**
  (estaban reservados para saltos en vivo; mate no los usa así, en progressive house con puntos de pivote
  calculados). No revertir asumiendo la regla vieja.
- **Estado real:** el escritor de hot cues **NO existe todavía**. Esta decisión **depende de la prueba de visibilidad en
  el XDJ-AZ**: mate la hizo para los marcadores de hot cue (se ven en la forma de onda con letra y color) y la da por
  cerrada; la de comentarios en el equipo no se hizo y no hace falta (la letra del pad ya alcanza). Mientras tanto
  **los cortes forzados de sección siguen ACTIVOS** en `cue_plan` (`forced_cuts`, `map_section_boundaries`,
  `section_phrase_bonus_residue`). `scripts/product/section_marks_v1.py` (marca → compás 1 más cercano, voto de frase
  mod 16, pregunta si una marca discrepa) está implementado y testeado pero **no conectado a nada**: no cablearlo antes
  de tiempo. El cambio futuro es UNO solo: sacar los cortes de `cue_plan` + escribir los hot cues, juntos. Las 11 marcas
  ya guardadas (3 tracks) no se migran: son posiciones absolutas y se llevan solas al compás 1 más cercano.
- **Escritor (cuando se construya):** PHA escribe solo sus propios hot cues, solo en los pads A–E, y nunca toca uno
  ajeno; un pad asignado ocupado por un hot cue ajeno es un conflicto que va a Review. Reconocimiento por **ID de fila /
  UUID de la foto de escritura**, no por texto. Los 16 hot cues de prueba de mate muestran: el color vive en
  `ColorTableIndex` (`Color=-1`), el RGB no está en `master.db`; la letra es fija por posición (`Kind`).
- **Marca de PHA en memory cues (2026-12-10):** una sola función, `es_cue_de_pha()` en
  `scripts/rekordbox_writers/pha_cue_identity_v1.py`, criterio **estricto** `^PHA [0-6][01][01]$` para lector, escritor y
  migración. Un comentario como "PHA algo" es una edición manual: se conserva, nunca se reemplaza. No volver a declarar
  el patrón en otro lado (hay un test que lo vigila).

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
- **PHRASE_UNCERTAIN kick-anchor severity (2026-10-21, implemented, applied).**
  `scripts/product/kick_anchor_review_v1.phrase_uncertain_severity()` can
  downgrade a `PHRASE_UNCERTAIN` flag from REVIEW to INFO severity (never
  moves a cue — it only reads `evaluate_phrase_rule()`'s already-computed
  UNCERTAIN status and real kick anchors) when ≥2 real kick anchors land
  EXACTLY (zero tolerance) on a multiple of 16 pulses (4 compases) from the
  quadrature origin. Real-data validation across the 47 phrase-aligned tracks:
  93.8% of real kick anchors land exactly on this subdivision once the origin
  itself is computed correctly (see next point) — only 4/64 anchors remain
  unexplained, 3 of them already-known cases (Deepmind's tonal pickup hit,
  Gai Barone "Anzoo"'s track-wide phase disagreement) and one open, unresolved
  indicio: **Solee — "Loslassen" (beat 644, t=306.9s)** scored just below the
  (already-discarded) P2d spectral-correlation threshold, suggestive of the
  same "ornamental hit, not a real kick" pattern as Deepmind, but NOT
  confirmed by ear — no action taken, listen before treating it as resolved.
  The 4 real `PHRASE_UNCERTAIN` tracks (Julian Millán, Maze 28, London
  Grammar, Redspace/NIQLA) all remain REVIEW severity — none has ≥2 exactly-
  aligned anchors. Do not lower the tolerance or the ≥2-anchor minimum without
  a new real-data measurement, same rule as everything else in this section.
  **Same-day bug, found and fixed by audit before being trusted further**: the
  quadrature origin must be the REAL, already shift-corrected q1 cue position
  (what the real cue pipeline actually writes), never the raw
  `quadratures[0]["start_seconds"]` — for 12/51 real tracks those two differ
  by 1–5 pulses (confirmed: the real written cue already carries a nonzero
  `shift_beats` the raw lookup ignores). `compute_phrase_kick_support()` now
  takes this corrected value as a required parameter instead of re-deriving
  it; do not revert to a self-computed origin inside that function.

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
