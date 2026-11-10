# HMM context resolver for Type-B (Harmonic Compatibility) — blind test result, 2026-10-17

## What this is

`scripts/product/hmm_resolve_v1.py` resolves "Tipo B" quadratures (Sistema A's Harmonic
Compatibility color, non-adjacent circle-of-fifths tie — see
`scripts/product/harmonic_compat_color_v1.py`) using forward-backward posteriors over
neighboring confident quadratures. Spec and its 12 tests (`tests/test_hmm_resolve_v1.py`)
came from an external design ("Opus"), used verbatim as an executable specification.

A separate loop-repetition grouping step was investigated first and found to not cleanly
separate "genuine repeated loop" from "generally static harmony" at quadrature-level chroma
granularity (even at a cosine-similarity threshold of 0.995, several tracks kept large
groups). A ceiling check (`ceiling_check.py`, also an executable spec from the same
design) showed building it could only safely resolve **1 more case** beyond what HMM alone
already resolves (`techo_seguro=1`, in the 0-4 "close the design with HMM + Neutro" range)
— so the grouping step was never built.

## Diagnostic measurement (not applied to production)

Of 51 "Test Armonía" tracks, 23 quadratures were Type B. HMM alone (τ=0.8, max_gap=2,
max_dist=2, q estimated only from consecutive CONFIDENT pairs) resolved **15/23**; 8
remained unresolved (ceiling check: 1 SIN_FUENTE, 2 UNA_FUENTE, 5 DOS_FUENTES). None of
this was ever written into the real per-track data (`output/memory_cue_library_preparation_v1/
full_frozen_hvr_v1/summary.json`'s `projected_cues`) — confirmed 2026-10-17: 14 of the 15
quadratures are still Neutro there. The 15th (ÜSHMÜEL — Sky Day Pretty, quadrature 9) shows
a color, but from the separately-approved, long-frozen 1-quadrature-island compression rule
in `src/memory_cue_projection.py` (merges an isolated Neutro quadrature into matching
neighbors on both sides) — not from the HMM, which coincidentally agreed with it.

## Blind test (the actual validation)

`scripts/product/blind_test_v1.py` (same provenance, 12 tests in `tests/test_blind_test_v1.py`)
built a real 26-trial session (15 HMM cases + 8 confident controls + 3 hidden repeats,
seed 20261017): each trial mixes the REAL track fragment (4 bars, real BPM, real tuning)
with a synthetic minor-triad pad referencing one candidate arc, A vs B, blind (no color/
arc/track/timestamp shown). Session + rendered audio: `output/blind_test_session_v1/`.

**Real listener result (2026-10-17): VERDICT = INCONCLUSO.**

- Controls: 6/6 decisive correct (p=0.016) — the listener discriminates fine when they do
  choose.
- Consistency (3 hidden repeats, A/B flipped): **1/3 consistent** (need ≥2/3) — **fails**.
  This alone makes the verdict INCONCLUSO regardless of the HMM-agreement rate: the test
  did not pass its own reliability check, so it cannot judge the HMM in either direction.
- HMM agreement (6 decisive of 15; 9 were non-decisive "ninguna combina"/"las dos
  combinan"): 4/6 agree, p=0.344 — not significant either way.
- "Ninguna combina" ("neither fits") came up in 47% of HMM trials vs 25% of control
  trials, with controls still discriminating perfectly — more consistent with genuine
  harmonic ambiguity in those specific quadratures (which is exactly why they were Type B
  to begin with) than with a flaw in the test's own audio montage (same mix recipe, same
  pad timbre/level/fragment length for both control and HMM trials).

## Current status

(2026-11-10 update: the `HARM_ENABLE_CONTEXT_RESOLVE` env-var flag described below was
removed as dead code — it had no reader anywhere, so it gated nothing; see CLAUDE.md.)
No production caller invokes `hmm_resolve_v1.resolve()`/`apply()` on real cues. The
module stays implemented and tested (12/12
G1-G7 tests pass) for when/if this gets revisited — a repeat of the blind test with better
consistency, or a different independent validation. No caller in the real pipeline invokes
it today. All 51 "Test Armonía" tracks' Type-B quadratures stay Neutro (except the one
compression-rule case above, unrelated to this feature).
