# Audio Style Similarity — Isolated Validation POC

**Status: WAITING ON HUMAN RANKING.** Phases 1-6 complete: benchmark
locked, EMBEDDING_NEAR slots filled with real Discogs-EffNet cosine
selections, blind ranking tool built and smoke-tested. Phases 7-10
(Spearman, decision gate, CLAP) are blocked on you completing the actual
listening/ranking session — nothing about model performance is claimed
or computed yet.

**Scope: isolated research only.** No changes to Discover, Track Registry,
Prepare, Mix Trainer, Rekordbox, the productive analysis pipeline, or any
frozen research output. All work lives under
`research/style_similarity_validation_v1/` and an isolated WSL Ubuntu venv
that never touches the main Windows `.venv`.

## Question being tested

Does an audio embedding model rank tracks by stylistic closeness the same
way a Progressive House DJ would, by ear? Not genre classification, not
BPM/key similarity, not energy prediction — purely "does this sound like
it belongs in the same set."

## Phase 1 — Bandcamp stream feasibility (real, confirmed)

Probed 8 real public release pages across 5 artists (Simon Vuarambon, Guy
J, Antrim, Ezequiel Arias) with no login:

- **Public playback: YES**, no auth needed for any of the 8.
- **Format/bitrate: real MP3, 128kbps, 44.1kHz stereo** — confirmed both
  via HTTP headers and by fully downloading and `ffprobe`-verifying one
  track end-to-end (`life_is_my_teacher.mp3`, 398.85s, bit_rate=128020,
  codec=mp3 — exact match to the page's own metadata).
- **Full track vs. preview: FULL TRACK**, not a 30-60s snippet — every
  probed stream's `Content-Length` matched the expected full-duration
  128kbps byte count (ratio 1.000 across all 8). This was a real,
  somewhat surprising finding worth stating plainly: Bandcamp streams the
  complete track for free listening; only the *download* is paywalled.
- **URL stability**: the `ts`/`token` query params form a signed URL. The
  `ts` value is an **expiry** timestamp roughly 24h out, not an issue
  time — so the URL is not permanent, but is stable well beyond the
  requested 10-15 minute window (re-tested after real elapsed time
  exceeding 15 minutes; all 8 still returned identical `Content-Length`).
  No long-term caching was built, per the task's own instruction.
- **Purchase-only / no-stream case**: found and cleanly skipped. Guy J's
  "Everyday EP" on Bedrock Records has `file: null` on both tracks in the
  real `data-tralbum` blob despite `unreleased_track: false` — a release
  with no public stream at all. **Refined finding while building the
  candidate pool (Phase 4)**: this is not rare — several *multi-track*
  releases (Loidis, Donato Dozzy, "OR") stream only ONE track publicly
  and leave the rest `file: null`; per-track checking (not per-release)
  is required, and the code already does this correctly.
- **Real Bandcamp help-center note** (not independently tested here):
  Bandcamp documents a default minimum of 3 full plays before a
  purchase-nag dialog — believed to be player-UI/cookie-gated, not a raw
  CDN restriction, but flagged as a real usage-quota risk if this POC
  were ever scaled past a handful of tracks.

No major assumption was false — proceeded directly to Phase 2 per the
task's own checkpoint rule.

Raw data: `research/style_similarity_validation_v1/bandcamp_stream_probe.json`.

## Phase 2 — Model A environment (Discogs-EffNet / Essentia)

**Real, load-bearing environment finding**: `essentia-tensorflow` has
**never published a Windows wheel** — confirmed by enumerating all 15
PyPI releases ever published (only macOS + manylinux/Linux wheels exist).
This was checked live via PyPI's JSON API, not assumed from old docs.

**Resolution (confirmed with you before proceeding)**: set up an isolated
environment inside the machine's existing WSL2 Ubuntu distro — chosen
over Docker (not installed on this machine) and over waiting for a
Windows wheel (none has ever existed). This is fully separate from the
Windows product `.venv`; it only touches WSL Ubuntu's own package state
(`python3-venv`/`python3-pip`/`ffmpeg` installed via apt, with your
explicit go-ahead).

- **Environment**: WSL2 Ubuntu, Python 3.14.4, project venv at
  `~/pha_style_similarity_poc/.venv` (inside WSL, not the Windows repo).
- **Package**: `essentia-tensorflow==2.1b6.dev1438` (the only version with
  a `cp314` manylinux wheel matching WSL Ubuntu's Python).
- **Checkpoint**: `discogs-effnet-bs64-1.pb` (18.4MB), downloaded from
  `https://essentia.upf.edu/models/feature-extractors/discogs-effnet/discogs-effnet-bs64-1.pb`
  into `~/pha_style_similarity_poc/models/` (WSL-local, not committed to
  the Windows git repo).
- **License**: per essentia.upf.edu/models.html, MTG's models (including
  this one) are **CC BY-NC-SA 4.0** — non-commercial, share-alike,
  attribution required — with a proprietary license available on request
  from UPF's Music Technology Group for commercial use. **This matters if
  this were ever productized**: PHA would need to either stay
  non-commercial or obtain that proprietary license before shipping
  Discogs-EffNet-derived features.
- **Verified working**: imported cleanly, ran real inference on the
  downloaded Simon Vuarambon track — see Phase 3.

## Phase 3 — Audio embedding strategy

Discogs-EffNet natively produces **one ~1280-dim embedding per ~1 second
frame** (confirmed empirically: a 398.85s track → 401 frames, ~3.5s
inference time on CPU for the whole track). Per the task's explicit
instruction, this native per-second granularity is used as-is rather than
forced into one 30-60s input.

Implementation (`research/style_similarity_validation_v1/extract_embedding.py`):
1. Load full track mono at 16kHz (the model's expected input rate).
2. For each of the 3 relative positions (25%/50%/75%), take a **local
   20-second window** centered on that position (clipped to track
   bounds) — this avoids blending an intro into the "25%" position on a
   wide window while still giving the model several seconds of real
   musical context (a single 1s frame alone is not musically meaningful).
3. Run the model on each windowed segment → per-window frame embeddings
   → mean-pool within the window → one 1280-dim vector per position.
4. Mean-pool the 3 position vectors → one final 1280-dim track vector.

Validated end-to-end on the real downloaded track: 3 windows of 19 frames
each (89.71-109.71s / 189.43-209.43s / 289.14-309.14s for a 398.85s
track), correctly pooled to a single 1280-dim vector.

## Phase 4 — Benchmark design (PROPOSED, not locked)

6 anchors × 5 candidates, all real Bandcamp releases (no fabrication),
each candidate tagged with its real provenance
(`TAG_SEARCH`/`KNOWN_SIMILAR`/`KNOWN_DIFFERENT`/`EMBEDDING_PROPOSED`/
`MANUAL`) per Phase 5's mixed-benchmark requirement:

- **Anchors**: Simon Vuarambon - "Mars"; Guy J - "Shaman"; Ezequiel Arias
  - "So Many Stars"; Antrim - "We Are One"; Jody Wisternoff - "Otherworld";
  Jody Wisternoff - "Rain" (feat. Sian Evans).
- **KNOWN_SIMILAR/KNOWN_DIFFERENT are my hypotheses only** (label
  ecosystem, genre-tag distance) — explicitly NOT finalized, per the
  task's own correction that this requires your musical judgement, not
  mine. Candidates like Shpongle ("Remember The Future") and Sully
  ("Flux") are proposed controls (genuinely distant genres); D-Nox/Kasey
  Taylor/Dilby tracks are proposed KNOWN_SIMILAR hypotheses via shared
  label ecosystems (Moments, Sudbeat).
- **EMBEDDING_PROPOSED is PENDING for 5 of 6 anchors** — only Simon
  Vuarambon's slot is filled, reusing a real result from a genuine prior
  live run of the (unrelated, product-side) style-ranking algorithm
  against that exact anchor. Filling the other 5 requires running
  Discogs-EffNet over a broader per-anchor pool, deferred until the rest
  of the benchmark is confirmed, since it would waste compute on
  candidates you might replace.
- Full detail, every real URL/tag/provenance note:
  `research/style_similarity_validation_v1/experiment.json`.

**This file is explicitly NOT locked.** Per your instruction, I proposed
it; you review/replace before Phase 5 onward proceeds.

## Phase 5 — Benchmark locked (revised after your review)

Your review caught real design flaws in the first proposal, all corrected
before locking:
- Renamed `KNOWN_SIMILAR`/`KNOWN_DIFFERENT` (false ground-truth framing)
  to provenance-only names: `LABEL_ECOSYSTEM`, `ECOSYSTEM_ADJACENT`,
  `TAG_SEARCH`, `BROAD_DISCOVERY`, `EMBEDDING_NEAR`, `DISTANT_CONTROL`.
- Anchors changed to 2× Simon Vuarambon (Mars, Morgana — different
  shades), 2× Guy J (Shaman, On The Go — different shades), 1× Ezequiel
  Arias, 1× Antrim. Jody Wisternoff anchors removed (kept as candidates).
- Candidate reuse reduced: 21 unique tracks across 30 slots, max reuse 2
  anchors per candidate (down from heavy Shpongle/Sully/D-Nox repetition).
- All 4 previously-unresolved candidates (DECIMA, Bajo Control EP, KRUX,
  Dystopia — placeholder/unverified URLs) dropped, not patched.
- One real finding surfaced while sourcing candidates: **Bedrock Records
  has zero labelmates with a public stream** (checked all 16 releases) —
  Guy J's own two anchors are the only Bedrock tracks that stream at all.
  Sudbeat substituted as the real same-scene label for Guy J's
  LABEL_ECOSYSTEM slots, documented as such, not silently swapped.

## Phase 5B — EMBEDDING_NEAR (real Discogs-EffNet selections)

Downloaded real audio for all 6 anchors + a 25-track candidate pool (21
already-assigned candidates + 4 fresh, never-assigned tracks added
specifically to widen the search space), computed real embeddings for
all 31 tracks via the Phase 2/3 WSL pipeline, then cosine-ranked each
anchor's eligible pool (excluding the anchor artist's own discography and
that anchor's other 4 assigned candidates).

**A real methodological finding, corrected before finalizing**: a first
pass that strictly forbade any cross-anchor candidate reuse left only the
4 never-assigned tracks eligible, and one of them ("Loon" by 80KIDZ) won
EMBEDDING_NEAR for **all 6 anchors** — a degenerate result with no
diagnostic value, reported to you rather than silently accepted. Fixed by
enforcing the same global reuse cap (≤2 anchors per candidate) already
approved for the rest of the benchmark, greedily assigning the globally
highest-cosine (anchor, candidate) pairs first. Final picks are 6
genuinely distinct candidates (Kasey Taylor, Shonky, D-Nox ×2 tracks,
Sahar Z, Juan Lagisquet), each reaching — never exceeding — the cap.
Cosine similarity values are stored in `experiment.json` for
reproducibility but are never served to the blind ranking tool.

## Phase 6 — Blind ranking tool (built, smoke-tested)

`research/style_similarity_validation_v1/eval_tool/` — a ~150-line
zero-dependency Node static server (`server.mjs`, binds to
`127.0.0.1:5301` only) + a plain HTML/JS page (`index.html`). Run with:

```
node research/style_similarity_validation_v1/eval_tool/server.mjs
```

then open `http://127.0.0.1:5301/` in a browser.

**Blindness is enforced server-side**, not just by what the page happens
to render: the `/experiment.json` route strips every field except
`artist`/`title`/`localAudio` before it ever reaches the browser — a
curious evaluator opening DevTools still cannot see provenance, cosine
scores, tags, label, or control status, because that data was never sent.
Verified via `curl` (`contains provenance anywhere: false`, `contains
cosine anywhere: false`) and a headless Chrome DOM dump (renders "Anchor
1 / 6", "Simon Vuarambon — Mars", nothing else).

Candidate order is shuffled once per anchor per session (Fisher-Yates,
client-side) and held stable for that session; real candidate identity
is tracked only in page memory (never rendered) so it can be saved
alongside the human's 1-5 rank on submit. Results save to
`research/style_similarity_validation_v1/human_rankings.json` — a
separate file, `experiment.json`'s provenance/data is never touched by
the tool.

## Phases 7-11 (blocked on your session)

- Phase 7: cosine-rank each anchor's 5 candidates for real — code is
  ready (same approach as Phase 5B), but results will not be computed or
  looked at until your human ranking is saved, per your explicit
  instruction not to reveal model rankings early.
- Phase 8: Spearman per anchor, mean Spearman, top-1 agreement — cannot
  be computed until `human_rankings.json` has real data.
- Phase 9: apply the provisional research gate thresholds
  (≥0.60 clear promise / 0.30-0.60 ambiguous / <0.30 poor).
- Phase 10: CLAP decision — deferred until Phase 9's real result exists.

## Files created so far

```
research/style_similarity_validation_v1/
  bandcamp_stream_probe.json   - Phase 1 raw findings
  experiment.json              - Phase 4 PROPOSED benchmark (not locked)
  extract_embedding.py         - Phase 3 embedding extraction (validated)
  select_tracks.json           - Phase 1 track selection used for probing
  probe_raw_output.json / probe_raw_output2.json - raw tralbum fetch dumps
  tmp_audio/life_is_my_teacher.mp3 - one real downloaded track (kept for
    reproducibility of the Phase 2/3 validation above; not redistributed)
docs/STYLE_SIMILARITY_VALIDATION_V1.md  - this file
```

WSL-side (not in the Windows git repo, fully isolated):
`~/pha_style_similarity_poc/.venv`, `~/pha_style_similarity_poc/models/discogs-effnet-bs64-1.pb`.

## Limitations / caveats so far

- URL stability was confirmed within the token's ~24h expiry window, not
  proven permanent — do not persist these exact URLs anywhere long-lived.
- The Discogs-EffNet checkpoint is CC BY-NC-SA 4.0 — a real constraint on
  any future productization, not just a research footnote.
- 5 of 6 EMBEDDING_PROPOSED benchmark slots are still placeholders.
- Candidate reuse across anchors (to bound the real-fetch budget) means
  the benchmark is not maximally diverse; flagged as an open issue in
  `experiment.json` in case a fully distinct pool is wanted instead.
- No result yet — this document will be updated with Phases 6-10's real
  outcome once the human ranking is actually collected; nothing about
  model performance is claimed here.
