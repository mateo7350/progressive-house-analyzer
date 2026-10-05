# Review flags for "human ear" cases — V1

Status: **implemented, 2026-10-05** (designed 2026-09-30). Nothing here changes cues, colours or decisions - these
are purely informational doubts, like «Intro vacío» / «Frase incierta». `KICK_FILTER_POSSIBLE` only fires for a
track whose three extra percussion bands have been backfilled (`scripts/product/backfill_rhythm_other_bands_v1.py`,
`output/rhythm_kick_bars_v1/<key>.json`'s `other_bands_db` - absent means "not computed yet", never a guess).

## Why these flags exist

PHA proposes Memory Cues from detected changes in harmony, vocal and rhythm. Some of those changes can be computed
reliably. Others sit in cases the signal cannot settle on its own. No automatic music-structure system is exact:

- MIR structural segmentation benchmarks (MIREX "Structural Segmentation") score boundary detection well below a
  perfect F-measure.
- Human annotators of the same tracks (e.g. the SALAMI dataset) also disagree on where sections start.

So some doubt is inherent to the problem, not a temporary defect of this detector. The right way to handle it is to
**say which cues are uncertain and send them to the DJ's ear**. A hidden correction that pretends certainty would
be the wrong fix, and it goes against the product boundary: *PHA describes a timed map; the DJ interprets it.*

The two flags below form that set: **"cases the system cannot decide alone with confidence and that need a human
ear."** They are permanent, and they appear in «Para revisar» like any other doubt. A flagged cue is still
proposed; the flag only asks the DJ to listen before approving.

Neither flag enters the decision fingerprint (`review_decisions.fingerprint`). Adding or removing one never turns
an approval into "Decisión vieja".

## Flag 1 — "Posible filtro de kick" (`KICK_FILTER_POSSIBLE`)

- **Scope:** cues produced by the kick floor (`scripts/product/rhythm_kick_floor.py`, rule "e": ≥ 5 consecutive
  bars at ≤ −6 dB under the track's median kick).
- **Criterion (recommended variant):** during the kickless run, all three other percussive bands stay within 3 dB
  of their own track-normal level:
  - snare/clap 150–2000 Hz;
  - hats 2–6 kHz;
  - shakers > 6 kHz.

  In addition, the kick fades gradually: no one-bar drop of 8 dB or more on entering the run.
- **Why:** only the kick falling while everything else stays is the footprint of a high-pass filter, not of a
  breakdown.
- **Measured on 2026-09-30:** 43 of the 320 cues that rule "e" adds (23 tracks). With "bands stable" alone, without
  the gradual condition: 80 cues.
- **Data needed:** per-bar energy of the three other bands. Add it to `output/rhythm_kick_bars_v1/` (today it holds
  kick only) and to the analyzer's `kick_bars.json`.

## Flag 2 — "Cambio de ritmo al borde" (`RHYTHM_EDGE`)

- **Scope:** cues that exist only because the rhythm bit flipped
  (`scripts/product/rhythm_jump_rule.py`, on the activity after the kick floor).
- **Criterion:** the flip was allowed by a margin of less than 0.05. A flip passes when the step from the previous
  quadrature is ≥ 0.5 **or** the distance to the track threshold is ≥ 0.35. It is "at the edge" when every
  condition that passed did so by less than 0.05.

  Example: *Kostya Outta — Seguro* 7:04 azul. The step was 0.31, so it failed; the distance was 0.38, so it passed
  by 0.03. Rhythm had already been above the threshold since 6:33.
- **Measured on 2026-09-30:**
  - 24 cues over the whole analyzed set (1.6% of the proposed cues), in 20 tracks;
  - 20 of the 24 are also among the 447 "near the old fixed threshold" cues of 2026-09-29.
- **Data needed:** none new. Rhythm activity, kick values and the rule are already available when flags are
  computed.

## Where they show

The same flag system as «Intro vacío» / «Frase incierta»:

- **`scripts/rekordbox_writers/review_flags.py`:** `KICK_FILTER_POSSIBLE` and `RHYTHM_EDGE`, `REVIEW`-severity
  (never a blocker), reading `plan["rhythm_review_flags"]` (`{"kick_filter": [...], "edge": [...]}` windows,
  computed by `vocal_questions.rhythm_review_flags(ctx)` from `rhythm_kick_floor.kick_filter_windows` /
  `rhythm_edges_with_kick`, attached in `review_api.all_plans()` for every plan with a vocal/melody context).
- **`frontend/src/prepare/reviewLogic.ts`:** label in `REASON_LABEL`, entry in `REASON_ORDER` next to the melody
  windows; the list chip and the filter button appear automatically, with live counts.
- **Track detail:** the flag's `reason_es` names the times, e.g. «3:44: el kick baja de a poco pero hats y shakers
  siguen: escuchá si es un filtro» / «7:04: el ritmo cambia por muy poco: escuchá si el cambio es real».
- **Preguntas → Ritmo:** both become real si/no/no_sé doubts too (`vocal_questions.build_bit_questions`, reason
  texts in `RHYTHM_REASON_TEXT`), not just visual chips - see `docs/PREGUNTAS_V1.md`.

## Implementation (2026-10-05)

1. The three extra bands per bar: `rhythm_kick_floor.other_bands_bar_db` (same HPSS decomposition/bar-binning as
   kick, disjoint frequency windows: snare/clap 150–2000 Hz, hats 2000–6000 Hz, shaker > 6000 Hz). Backfilled into
   every track that already has kick data, merged into the SAME `kick_bars.json` (kick itself untouched, same
   schema so a track not yet backfilled keeps working exactly as before) via
   `scripts/product/backfill_rhythm_other_bands_v1.py`.
2. `rhythm_kick_floor.kick_filter_quadratures`/`kick_filter_windows`: a quadrature only flags when the kick floor
   actually changed its rhythm bit (not merely "kickless") AND its covering kickless run(s) pass the criterion
   (every bar of the three other bands within `BAND_STABLE_DB`=3 of their own track median; no one-bar kick drop
   of `KICK_FADE_DROP_DB`=8 or more right where the run starts). Unit tests: `tests/test_rhythm_human_ear_flags_v1.py`.
3. Flags/labels/order/Preguntas wiring above; tests for the chip, the filter and the new Preguntas-Ritmo reason.
4. Validated: full test suites (both venvs) before/after identical except the new tests; `data/` byte-identical to
   the session's backup; checked live in Edge on a copy (the chip, its filter button with a live count, and the
   Preguntas-Ritmo question with the kick-filter reason text, all confirmed against the real, partially-backfilled
   library). The exact 2026-09-30 counts (43 and 24) were measured on a different, smaller per-bar computation and
   are not reproduced exactly here; the library-wide count once the backfill finishes is the current reference.
