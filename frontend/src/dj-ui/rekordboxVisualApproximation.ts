// REKORDBOX_VISUAL_APPROXIMATION
//
// What this is: a small set of constants used ONLY to make our own 3-band
// (PWV6/PWV7) renderer visually resemble real Rekordbox/CDJ-3000 screens.
//
// What this is NOT: Pioneer's real, proprietary rendering formula. Neither
// Deep Symmetry (djl-analysis) nor rekordcrate has published a confirmed
// formula for how Rekordbox turns PWV6/PWV7 bytes into on-screen height -
// both projects say so explicitly (Deep Symmetry: "we have not yet found an
// approach that perfectly matches what we see in rekordbox"). This file
// does not claim to have found it either.
//
// Data provenance:
//   - low/mid/high raw byte values: 100% real, unmodified PWV6 (overview)
//     and PWV7 (detail) data, read via the existing export script. Byte
//     order [low, mid, high] is unchanged from prior sessions.
//   - W_LOW / W_MID / W_HIGH below: OUR OWN visual weighting, chosen by a
//     small documented grid search (see comparison_notes in the same
//     conversation) that matched the overall blue/orange/white area
//     proportion of the one real Rekordbox reference screenshot available
//     in this project (design-export/.../uploads/pasted-1789505769953-0.png
//     - a DIFFERENT track, not same-track Escape Velocity, because no
//     same-track screenshot file was ever provided to compare against
//     pixel-for-pixel). This is an approximation, not a validated match to
//     Escape Velocity's own real Rekordbox screen.
//
// Method: f(x) = x (linear, unchanged) for now; display_band = f(raw) * W_BAND,
// then stacked cumulatively from a single shared baseline. No per-timestamp
// tuning, one fixed triplet for the whole track, same triplet for both
// PWV6 (overview) and PWV7 (detail).
export const REKORDBOX_VISUAL_APPROXIMATION_WEIGHTS = {
  low: 2.0,
  mid: 0.7,
  high: 0.5,
} as const

/** Global vertical gain of the 3-band overview, the same for the three bands after their weights (CDJOverview). */
export const OVERVIEW_3BAND_GAIN = 2.0
