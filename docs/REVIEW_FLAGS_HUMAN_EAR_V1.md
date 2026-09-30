# Review flags for "human ear" cases — design v1 (pending, not implemented)

Status: **design only, 2026-09-30.** To be implemented after the class. Nothing here changes cues, colours or
decisions.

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

- **`scripts/rekordbox_writers/review_flags.py`:** a new `REVIEW`-severity flag (never a blocker) whose `data`
  holds the cue times.
- **`frontend/src/prepare/reviewLogic.ts`:**
  - a label in the reason map;
  - an entry in `REASON_ORDER`, next to `PHRASE_UNCERTAIN`;
  - the list chip and the filter button appear automatically.
- **Track detail:** the flag's `reason_es` names the times, e.g. «3:44 y 4:00: el kick baja de a poco pero hats y
  shakers siguen: escuchá si es un filtro» / «7:04: el ritmo cambia por muy poco: escuchá si el cambio es real».

## Implementation steps (after the class)

1. Store the three extra bands per bar, copied from the 2026-09-30 per-bar computation. Verify by recomputing
   three tracks with the product function.
2. Add both flag computations next to the rules they describe, with unit tests.
3. Add the flags, labels and order; add tests for the chip and filter.
4. Validate:
   - photo of the whole library before and after — cues and decisions identical, only flags added;
   - the counts above match (43 and 24);
   - check in Edge on a copy.
