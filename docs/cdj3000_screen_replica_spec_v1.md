# CDJ-3000 Performance Screen — Visual Replica Spec v1

**Status: draft spec for an isolated visual POC. Not implemented against a
pixel-measured photo/screenshot — see "Reference used" below.** No firmware,
Pioneer assets, fonts, icons, or binaries were consulted or copied. This
describes a from-scratch recreation of the *layout/behavior* of the CDJ-3000
Performance (waveform) screen, built with our own React/CSS/Canvas.

## Reference used

No screenshot or photo of a real CDJ-3000 screen was available inside this
project or the audited `cdj3k-emu` repo (that repo's audit already confirmed
it contains no screen-rendering code or captured screenshots worth using —
it's a firmware/QEMU emulator, not a UI reference source). This spec is
built from general, widely-published knowledge of the CDJ-3000/CDJ-2000NXS2
Performance screen (product photos, reviews, and Pioneer's own marketing
material commonly seen online) — **not from a photo I measured pixel-by-pixel.**

Everything below is therefore **approximate and should be treated as a
first-pass hypothesis**, especially:
- exact aspect ratio / resolution of the LCD,
- exact RGB-waveform frequency-to-color mapping,
- exact key-badge coloring convention,
- exact spacing/margins in px.

**If you can provide one or more of the following, I can refine this spec to
be much more accurate:**
1. A screenshot or clear photo of a CDJ-3000 (or CDJ-2000NXS2/3000-alike)
   Performance screen, ideally straight-on, in "wide waveform" view.
2. Confirmation of which specific view you mean by "Performance screen" (CDJ-3000
   has multiple screen modes — this spec assumes the default full-width
   "stretched" waveform view with overview strip, not the browse/library view
   or the narrower classic-CDJ layout).

Proceeding with this best-effort spec per your instruction that sub-pixel
precision isn't required yet.

## Scope: which view

Replicating the **main performance/waveform view** of a single deck: track
info header, large zoomed ("stretched") waveform, thin full-track overview
waveform, and the elapsed/remaining/BPM/key info row. Not replicating: browse
screen, hot-cue-bank editing screen, effects screen, or menu/utility screens.

## Overall geometry

- Aspect ratio of the useful LCD area: **~5:3 (≈1.67:1)**, landscape. Treated
  as a single CSS aspect-ratio box that scales; not tied to a literal pixel
  resolution.
- No hardware bezel/jog wheel/buttons are replicated — only the LCD content
  area, per the POC's scope (screen only, no physical control replica).
- No Pioneer/CDJ logo or branding text anywhere in the replica.

## Regions (top → bottom), as % of total screen height

| Region | Height % | Contents |
|---|---|---|
| Header/status bar | 0–14% | Track title (left, truncated/marquee-capable), small status icons (right) |
| BPM/Key/Tempo row | 14–24% | BPM (large, right side), Key (colored badge), tempo/pitch % (small) |
| Zoomed waveform | 24–62% | Full-width scrolling waveform, playhead, beat/bar ticks, phrase-structure strip along the bottom edge of this region |
| Overview waveform | 62–76% | Full-track thin waveform, playhead tick, viewport indicator rectangle |
| Time/info row | 76–100% | Elapsed time (large, left), Remaining time (large, right), small BPM/key repeat (optional, lower priority) |

Left/right margins: ~3% of width on each side for all rows except the
waveform regions, which run edge-to-edge (matching the real device's
full-bleed waveform).

## Zoomed waveform region detail

- Playhead: a fixed vertical line at **~28% from the left edge** of the
  region. The waveform scrolls right-to-left beneath it as the track plays
  (fixed-playhead / moving-waveform behavior — the common default CDJ look).
- Beat ticks: thin vertical marks at the bottom edge of the waveform, one per
  beat; every 4th (bar) tick taller/brighter; every 32-beat phrase boundary
  gets a small numbered marker (phrase index) — this reuses the existing
  `phrase_analysis.py` grid concept, but in the POC this is driven by mock
  beat times, not a real analysis.
- Phrase/structure strip: a thin (~4–6% of screen height) colored segment
  bar directly under the zoomed waveform, one flat color per structural
  segment (mock segments in the POC; not derived from any real classifier).
- Hot-cue/memory markers: small colored triangles at the top edge of the
  waveform region at their timestamp (mock positions in the POC).

## Overview waveform region detail

- Same horizontal scale as the full track (0 to track duration mapped to
  0–100% width), always fully visible, does not scroll.
- A translucent rectangle overlay shows what portion of the track the
  zoomed waveform above is currently showing.
- A thin playhead tick at the current-time position.

## BPM / Key / Tempo placement

- BPM: large tabular-numeral text (biggest numeric element on screen besides
  possibly elapsed time), right-aligned in the BPM/Key row.
- Key: a small colored rounded badge (e.g. "8A") to the left of BPM. Color
  is a simplified placeholder palette in this POC (not a verified Pioneer/
  Rekordbox key-color table — flagged as approximate).
- Tempo/pitch %: small text near BPM (e.g. "+2.3%"), lower visual priority.

## Elapsed / remaining time placement

- Elapsed: large monospace numerals, bottom-left, format `M:SS.ss` (matches
  common CDJ convention of showing centiseconds).
- Remaining: large monospace numerals, bottom-right, format `-M:SS.ss`.
- Both are the second-largest text element on screen after BPM.

## Typography hierarchy (largest → smallest)

1. BPM value
2. Elapsed / Remaining time
3. Track title
4. Key badge text
5. Tempo % / small status labels (uppercase, wide letter-spacing)

Font: a plain geometric/tabular sans-serif (system UI monospace/sans stack)
— no proprietary or extracted font is used; this is a stand-in, not a claim
of visual identity with Pioneer's actual on-device font.

## Color palette (dark LCD aesthetic)

- Screen background: near-black (`#050607`–`#0a0c0f` range).
- Primary text: off-white (`#e8ecf1`).
- Secondary/label text: dim gray-blue (`#6c7686`).
- BLUE waveform: single hue, bright cyan-blue foreground (`#3fb6ff`-ish) on
  a darker blue-black waveform-track background.
- RGB waveform: per-frequency blended color, **low = blue, mid = green,
  high = red** (this is the commonly cited Pioneer convention; flagged as
  knowledge-based, not verified against a real unit).
- 3-Band waveform: **low = blue, mid = orange, high = white**, rendered as
  layered/stacked bands per column (not a single blended hue) — this is the
  detail that most needs to look "chunky"/segmented rather than smoothly
  gradient-blended to read as CDJ-authentic.
- Phrase/structure strip: flat saturated colors per segment (placeholder
  palette, mock data only).
- Playhead: bright white/cyan vertical line, slightly wider than 1px for
  visibility.

## Known biggest uncertainty

The single largest fidelity risk in this spec is **not having a real
reference image**. Region percentages, the exact RGB/3-band color mapping,
and the key-badge color convention are all best-effort. A real screenshot or
photo would let a v2 of this spec tighten all of the above.
