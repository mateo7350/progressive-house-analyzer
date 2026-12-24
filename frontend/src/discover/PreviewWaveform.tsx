// Mini waveform strip for a Discover card (2026-10-15, reskinned per the "3-band look, not real 3-band data"
// request; tuned on real usage feedback - full card width + the app's own accent tone, "stacked layers" instead of
// one flat-gradient mass, energy-change marks, and a minute ruler). A small, self-contained renderer, NOT the
// "Para revisar" / Mix Trainer CDJWaveform/CDJOverview components (those live under dj-ui/, off-limits here).
//
// The time ruler below the strip replicates (does NOT import) the minute-tick pattern CDJOverview.tsx already
// draws for Review's own long overview strip (confirmed by reading it: minor ticks every 30s, major labeled ticks
// every 60s as "N:00", a thin divider above the tick row) - that code is tightly coupled to CDJOverview's own
// canvas drawing pass (shared ctx/lineY/etc, not a separate exportable layer), so this is a parallel, independent
// implementation for this SVG-based component, not a shared one. Minute LABELS are plain positioned HTML text, not
// SVG text inside the viewBox: this component's viewBox is stretched non-uniformly (`preserveAspectRatio="none"`,
// different X/Y scale factors) so real text in viewBox coordinates would read visibly squished - the tick LINES
// (direction-insensitive geometry) stay in the SVG, the text sits in a plain CSS-positioned layer on top.
//
// The "3 layers" of the waveform itself are NOT 3 frequency bands - there is only ONE real signal (an RMS-per-
// bucket envelope, already scaled server-side to THIS track's own 90th-percentile - see discoverWaveformCache.ts's
// header comment for why RMS + per-track scaling replaced the original true-sample-peak/fixed-0..1 version). The
// layered feel comes from drawing that SAME envelope three times with different, deliberately cosmetic treatments
// (smoothing / vertical scale / opacity / lightness within one hue) - never a second hue, never anything that
// claims to be a separate low/mid/high. theme.ts's note that "waveform/CDJ visuals are not part of this system" is
// about dj-ui/ staying visually separate from the app shell, not about this component, which IS app-shell chrome -
// these colors are oklch variants of the app's own accent hue (280), not a new palette.
import { useId } from 'react'
import { colors, FONT_MONO } from '../app/theme'
import { detectEnergyChanges } from './energyChangeDetector'

export interface PreviewWaveformProps {
  /** RMS per bucket, already scaled to this track's own 90th percentile by discoverWaveformCache.ts - typically
   * 0..~1.3 (values above 1 are real: louder-than-typical moments for this track, e.g. a drop). Clamped for
   * drawing, never clipped away from the data itself. */
  envelope: number[]
  height?: number
  /** Marks a handful of points where the energy changes a lot and stays changed (energyChangeDetector.ts) - never
   * beat/bar/quadrature detection, just "the level moved a lot around here". No time label on the mark itself -
   * the minute ruler below the strip gives the time reference. Defaults on; pass false to render the strip alone. */
  showEnergyChanges?: boolean
  /** Real track duration - needed to place the minute ruler's ticks. No ruler is drawn without it. */
  durationSeconds?: number
}

/** Values above this read as "louder than typical for this track" and are allowed to crowd the very top of the
 * strip (even slightly past the headroom) - a visual cue that something stands out, not a data limit. */
const MAX_DRAW_VALUE = 1.2

/** Fixed internal coordinate width for the viewBox - the actual rendered width is 100% of the parent (set via the
 * `width="100%"` attribute below), so this number only has to be a convenient scale for the point math, not a real
 * pixel size. */
const VIEW_WIDTH = 400

/** Ruler geometry, in real pixels (the svg's overall height attribute is set directly in px, so Y-axis viewBox
 * units equal real px - only X is non-uniformly stretched - see header comment). Mirrors CDJOverview.tsx's own
 * proportions (divider, then a gap, then ticks) at a scale that fits a small card. */
const RULER_TICK_LENGTH = 5
const RULER_GAP = 2
/** Separate from RULER_TICK_LENGTH on purpose: the label text (8px font) needs more vertical room than the tick
 * marks alone - giving both the same height squeezed the label's line-height below its own font-size, which
 * visually crushed each label against the tick above it. */
const LABEL_ROW_HEIGHT = 9
const RULER_HEIGHT = RULER_GAP + RULER_TICK_LENGTH + LABEL_ROW_HEIGHT

/** Simple centered moving average - the one cosmetic transform applied to produce the "back" layer's softer
 * silhouette. Not a real low-pass filter on audio; just smoothing of the already-computed amplitude values. */
function movingAverage(values: number[], window: number): number[] {
  const half = Math.floor(window / 2)
  return values.map((_, i) => {
    let sum = 0
    let count = 0
    for (let j = i - half; j <= i + half; j++) {
      if (j >= 0 && j < values.length) {
        sum += values[j] ?? 0
        count++
      }
    }
    return sum / count
  })
}

/** One oklch lightness variant of the app's own accent HUE (280, the same hue as colors.accent/accentHover) - the
 * "different layer" feel comes from varying lightness/opacity of this single hue, never a different hue. */
function accentTone(lightness: number): string {
  return `oklch(${lightness} 0.135 280)`
}

function layerPoints(amps: number[], stepX: number, height: number, top: number, scale: number): string {
  const usable = (height - top) * scale
  const points: string[] = [`0,${height}`]
  for (let i = 0; i < amps.length; i++) {
    const x = i * stepX
    const y = height - (amps[i] ?? 0) * usable
    points.push(`${x.toFixed(2)},${y.toFixed(2)}`)
    points.push(`${(x + stepX).toFixed(2)},${y.toFixed(2)}`)
  }
  points.push(`${VIEW_WIDTH},${height}`)
  return points.join(' ')
}

interface RulerTick {
  seconds: number
  xPercent: number
  isMinute: boolean
}

/** 30s-spaced ticks up to `durationSeconds`, flagging which ones land on a whole minute (CDJOverview's own rule:
 * minor tick every 30s, major labeled tick every 60s). Empty for a track shorter than 30s or an unknown duration. */
function buildRulerTicks(durationSeconds: number): RulerTick[] {
  if (!durationSeconds || durationSeconds < 30) return []
  const ticks: RulerTick[] = []
  for (let sec = 30; sec <= durationSeconds; sec += 30) {
    ticks.push({ seconds: sec, xPercent: (sec / durationSeconds) * 100, isMinute: sec % 60 === 0 })
  }
  return ticks
}

export default function PreviewWaveform({ envelope, height = 28, showEnergyChanges = true, durationSeconds = 0 }: PreviewWaveformProps) {
  if (envelope.length === 0) return null
  const n = envelope.length
  const stepX = VIEW_WIDTH / n
  const amps = envelope.map((v) => Math.min(MAX_DRAW_VALUE, Math.max(0, v)))
  const smoothed = movingAverage(amps, 5)
  // minGapSeconds=7 (the middle of the user's requested 6-8s range): collapses the handful of marks a choppy/
  // stutter-edit breakdown would otherwise produce into its single strongest moment, at the cost of occasionally
  // missing one very fast real transition - an accepted trade-off, not an oversight (see the design discussion).
  const marks = showEnergyChanges ? detectEnergyChanges(envelope, { minGapSeconds: 7 }) : []
  const top = Math.max(2, height * 0.08) // a hair of headroom so a full-scale peak doesn't touch the very top edge
  const rulerTicks = buildRulerTicks(durationSeconds)
  const hasRuler = rulerTicks.length > 0
  const tickZoneHeight = hasRuler ? RULER_GAP + RULER_TICK_LENGTH : 0
  const svgHeight = height + tickZoneHeight // the svg draws the waveform + tick marks only, never the label text
  const containerHeight = height + (hasRuler ? RULER_HEIGHT : 0) // reserves room for the label row too (plain HTML, below the svg)
  const labelRowTop = height + tickZoneHeight

  // Back layer: the smoothed envelope, full height, faint and dark - a soft "shadow" the other layers sit on top
  // of. Mid layer: the raw envelope, slightly shorter, medium tone/opacity - the main silhouette. Front layer: the
  // raw envelope again, shorter still and brightest - reads as the "nearest" layer, same trick CDJWaveform's own
  // high band uses (narrower, brighter, drawn last) even though here it is literally the same data as the mid
  // layer, just rescaled/recoloured.
  const backPoints = layerPoints(smoothed, stepX, height, top, 1.0)
  const midPoints = layerPoints(amps, stepX, height, top, 0.78)
  const frontPoints = layerPoints(amps, stepX, height, top, 0.56)

  const gradId = `preview-waveform-back-${useId()}`
  return (
    <div style={{ position: 'relative', width: '100%', height: containerHeight }}>
      <svg
        data-testid="preview-waveform"
        width="100%"
        height={svgHeight}
        viewBox={`0 0 ${VIEW_WIDTH} ${svgHeight}`}
        preserveAspectRatio="none"
        style={{ display: 'block' }}
        aria-hidden="true"
      >
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={accentTone(0.4)} stopOpacity={0.15} />
            <stop offset="100%" stopColor={accentTone(0.4)} stopOpacity={0.4} />
          </linearGradient>
        </defs>
        <polygon points={backPoints} fill={`url(#${gradId})`} />
        <polygon points={midPoints} fill={accentTone(0.56)} fillOpacity={0.55} />
        <polygon points={frontPoints} fill={accentTone(0.74)} fillOpacity={0.9} />
        {marks.map((m) => {
          const x = m.bucket * stepX
          return <line key={m.bucket} x1={x} y1={0} x2={x} y2={height} stroke="oklch(0.92 0.04 280)" strokeWidth={1} strokeOpacity={0.8} />
        })}
        {rulerTicks.length > 0 && (
          <>
            <line x1={0} y1={height} x2={VIEW_WIDTH} y2={height} stroke={colors.buttonBorder} strokeWidth={1} />
            {rulerTicks.map((t) => (
              <line
                key={t.seconds}
                x1={(t.xPercent / 100) * VIEW_WIDTH}
                y1={height + RULER_GAP}
                x2={(t.xPercent / 100) * VIEW_WIDTH}
                y2={height + RULER_GAP + RULER_TICK_LENGTH}
                stroke={t.isMinute ? colors.textFaint : colors.buttonBorder}
                strokeWidth={t.isMinute ? 1.5 : 1}
              />
            ))}
          </>
        )}
      </svg>
      {rulerTicks
        .filter((t) => t.isMinute)
        .map((t) => (
          <span
            key={t.seconds}
            style={{
              position: 'absolute',
              left: `${t.xPercent}%`,
              top: labelRowTop,
              transform: 'translateX(4px)',
              fontFamily: FONT_MONO,
              fontSize: 8,
              lineHeight: `${LABEL_ROW_HEIGHT}px`,
              color: colors.textFaint,
              whiteSpace: 'nowrap',
              pointerEvents: 'none',
            }}
          >
            {t.seconds / 60}:00
          </span>
        ))}
    </div>
  )
}
