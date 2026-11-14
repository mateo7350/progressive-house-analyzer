import { useEffect, useRef } from 'react'
import type { PhraseSegment } from './mockData'
import { skinColors, type WaveformSource } from './waveformSource'
import type { RealTrackWaveform } from '../data/realWaveformData'
import { REKORDBOX_VISUAL_APPROXIMATION_WEIGHTS } from './rekordboxVisualApproximation'
import type { Marker } from './markers'

export type WaveformMode = 'blue' | 'rgb' | 'threeBand'

interface CDJWaveformProps {
  source: WaveformSource
  /** Real Rekordbox ANLZ data for this deck, if loaded. When present, all
   * three modes ('rgb', 'blue', 'threeBand') render directly from it - no
   * synthetic/mock data, no jitter. 'threeBand' uses PWV7 (detail) /
   * PWV6 (preview), never reassigned from PWV5. */
  real: RealTrackWaveform | null
  currentTimeSeconds: number
  beatTimes: number[]
  phraseSegments: PhraseSegment[]
  mode: WaveformMode
  pxPerSecond?: number
  playheadRatio?: number // fraction of width from the left, e.g. 0.27
  /** Optional fixed points (e.g. Mix Trainer question A/B), drawn in
   * addition to the live playhead. Only visible if within the current
   * zoomed window - use CDJOverview's markers for always-visible points
   * regardless of distance. */
  markers?: Marker[]
  /** When true, hides the live playhead line - it means nothing on a
   * static question screen. Defaults to false so cdj-poc.html (the
   * dual-deck POC) is completely unaffected. */
  minimal?: boolean
  /** Optional translucent time ranges (e.g. Para revisar's quadratures, cue to
   * next cue) painted over the waveform's full height, BEHIND the grid and the
   * waveform itself. Omitted/empty = nothing is drawn and every existing caller
   * (Mix Trainer, cdj-poc) renders exactly as before. */
  spans?: WaveformSpan[]
}

export interface WaveformSpan {
  startSeconds: number
  endSeconds: number
  color: string
  /** 0..1, default SPAN_DEFAULT_OPACITY - low, so the waveform colours stay readable. */
  opacity?: number
}

export const SPAN_DEFAULT_OPACITY = 0.16

const BG = '#050607'
const PLAYHEAD_COLOR = '#ffffff'

/** Marker: a vertical guide line only - no badge, no letter, no structural
 * label. Dashed unless `marker.style === 'solid'` (default preserves every
 * pre-existing marker's look exactly). Mirrors CDJOverview.tsx's drawMarker
 * exactly. */
function drawMarker(ctx: CanvasRenderingContext2D, x: number, height: number, marker: Marker) {
  ctx.save()
  ctx.shadowColor = marker.color
  ctx.shadowBlur = marker.glow ?? 5
  ctx.strokeStyle = marker.color
  ctx.lineWidth = 2
  ctx.setLineDash(marker.style === 'solid' ? [] : [5, 4])
  ctx.beginPath()
  ctx.moveTo(x, 0)
  ctx.lineTo(x, height)
  ctx.stroke()
  ctx.restore()
}

// Display-only gain on top of the already-normalized (0..1) real value,
// clamped so it can never exceed the drawable area - it does not alter or
// invent any underlying data, only how the same real value is scaled to
// pixels. Calibrated PER MODE because PWV7 (3-band) and PWV5/PWV3 (rgb/blue)
// have very different real dynamic ranges in these two tracks: RGB/BLUE's
// peaks (~p90 0.45-0.68 of their own 0..1 scale) are much taller relative to
// their own ceiling than 3-band's (~p90 0.29), so the same flat gain made
// RGB/BLUE clip to full height almost everywhere while 3-band looked normal.
// threeBand's entry is unused now (see REKORDBOX_VISUAL_APPROXIMATION /
// DETAIL_3BAND_GAIN below, which replaced the old mirrored+alpha 3-band
// renderer with a weighted stacked one); kept only so this map stays total
// over WaveformMode.
const VISUAL_GAIN: Record<WaveformMode, number> = { blue: 1.8, rgb: 1.8, threeBand: 3.6 }
function gain(unit: number, mode: WaveformMode): number {
  return Math.min(1, unit * VISUAL_GAIN[mode])
}

// REKORDBOX_VISUAL_APPROXIMATION gain for the detail (PWV7) 3-band stack -
// applied AFTER the per-band weights, to the combined stacked total. Real
// weighted-stack values on Escape Velocity's PWV7 detail peak just above 1.0
// even before any gain (p90 ~0.72), unlike the overview's PWV6 (p90 ~0.42),
// so this needs a much smaller gain than OVERVIEW_3BAND_GAIN.
const DETAIL_3BAND_GAIN = 1.3

/** Thin brighter edge along one band's own mirrored envelope (both halves)
 * - a real CDJ-3000 near-waveform reads as a fine, slightly lit outline
 * over the fill, not a flat painted block. Cosmetic only, drawn on top of
 * the already-filled bands. `dist` is that band's own per-column height
 * from midY (same array passed to drawEnvelope for the fill itself). */
function drawBandEdge(ctx: CanvasRenderingContext2D, dist: Float64Array, midY: number, strokeStyle: string) {
  const w = dist.length
  if (w < 2) return
  ctx.strokeStyle = strokeStyle
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.moveTo(0, midY - (dist[0] ?? 0))
  for (let x = 1; x < w; x += 1) ctx.lineTo(x, midY - (dist[x] ?? 0))
  ctx.stroke()
  ctx.beginPath()
  ctx.moveTo(0, midY + (dist[0] ?? 0))
  for (let x = 1; x < w; x += 1) ctx.lineTo(x, midY + (dist[x] ?? 0))
  ctx.stroke()
}

/** Continuous mirrored polygon fill for one band - ported from the Claude
 * Design export's drawEnvelope: one filled path across every pixel, not
 * discrete bars. This is what removes the "blocky" look. */
function drawEnvelope(ctx: CanvasRenderingContext2D, up: Float64Array, down: Float64Array, midY: number, color: string) {
  const w = up.length
  if (w < 2) return
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.moveTo(0, midY - (up[0] ?? 0))
  for (let x = 1; x < w; x += 1) ctx.lineTo(x, midY - (up[x] ?? 0))
  for (let x = w - 1; x >= 0; x -= 1) ctx.lineTo(x, midY + (down[x] ?? 0))
  ctx.closePath()
  ctx.fill()
}

/** Continuous per-column-colored fill for real Rekordbox waveform data: one
 * height + one real color per column (that is what PWV5 actually encodes -
 * not three overlaid bands). Linear interpolation only; nothing invented
 * between real samples. */
function drawColoredEnvelope(ctx: CanvasRenderingContext2D, heightPx: Float64Array, colorCss: string[], midY: number) {
  const w = heightPx.length
  for (let x = 0; x < w; x += 1) {
    ctx.fillStyle = colorCss[x] ?? '#000'
    const h = heightPx[x] ?? 0
    ctx.fillRect(x, midY - h, 1, h * 2)
  }
}

function sampleRealScalar(arr: Float64Array, resolutionHz: number, durationSeconds: number, t: number): number {
  if (t < 0 || t > durationSeconds) return 0
  const idx = t * resolutionHz
  const i0 = Math.floor(idx)
  const i1 = Math.min(arr.length - 1, i0 + 1)
  const f = idx - i0
  const a = arr[Math.max(0, Math.min(arr.length - 1, i0))] ?? 0
  const b = arr[i1] ?? 0
  return a + (b - a) * f
}

function sampleRealColor(colorRaw: Int32Array, resolutionHz: number, durationSeconds: number, t: number): [number, number, number] {
  if (t < 0 || t > durationSeconds) return [0, 0, 0]
  const idx = t * resolutionHz
  const n = colorRaw.length / 3
  const i0 = Math.floor(idx)
  const i1 = Math.min(n - 1, i0 + 1)
  const f = idx - i0
  const clamp = (i: number) => Math.max(0, Math.min(n - 1, i))
  const c0 = clamp(i0)
  const c1 = clamp(i1)
  const at = (i: number) => colorRaw[i] ?? 0
  const r = at(c0 * 3) + (at(c1 * 3) - at(c0 * 3)) * f
  const g = at(c0 * 3 + 1) + (at(c1 * 3 + 1) - at(c0 * 3 + 1)) * f
  const b = at(c0 * 3 + 2) + (at(c1 * 3 + 2) - at(c0 * 3 + 2)) * f
  return [r, g, b]
}

export default function CDJWaveform({
  source,
  real,
  currentTimeSeconds,
  beatTimes,
  phraseSegments,
  mode,
  pxPerSecond = 55,
  playheadRatio = 0.27,
  markers,
  minimal,
  spans,
}: CDJWaveformProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = window.devicePixelRatio || 1
    const rect = canvas.getBoundingClientRect()
    const cssWidth = Math.max(1, Math.floor(rect.width))
    const cssHeight = Math.max(1, Math.floor(rect.height))
    const width = Math.max(1, Math.floor(cssWidth * dpr))
    const height = Math.max(1, Math.floor(cssHeight * dpr))
    if (canvas.width !== width) canvas.width = width
    if (canvas.height !== height) canvas.height = height
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

    ctx.fillStyle = BG
    ctx.fillRect(0, 0, cssWidth, cssHeight)

    // Fixed pixel height, not a % of the canvas - so enlarging the waveform
    // area only enlarges the actual waveform drawing, not this guide strip.
    const phraseStripHeight = 12
    const waveHeight = cssHeight - phraseStripHeight
    const midY = waveHeight / 2
    const playheadX = Math.round(cssWidth * playheadRatio)
    const pxPerSec = pxPerSecond

    // optional spans: translucent blocks over the waveform's full height, drawn first (just over the background) so
    // the grid, the waveform and every marker stay on top. No spans -> this loop never runs.
    if (spans && spans.length) {
      for (const span of spans) {
        const x0 = playheadX + (span.startSeconds - currentTimeSeconds) * pxPerSec
        const x1 = playheadX + (span.endSeconds - currentTimeSeconds) * pxPerSec
        if (x1 <= 0 || x0 >= cssWidth) continue
        ctx.globalAlpha = Math.max(0, Math.min(1, span.opacity ?? SPAN_DEFAULT_OPACITY))
        ctx.fillStyle = span.color
        ctx.fillRect(Math.max(0, x0), 0, Math.min(cssWidth, x1) - Math.max(0, x0), waveHeight)
      }
      ctx.globalAlpha = 1
    }

    // beat / bar grid, drawn behind the waveform (matches the reference: thin ticks under a dense fill, brighter
    // every 4th beat, bar number every 4 bars). Drawn from each beat's OWN real time in `beatTimes` (one entry
    // per actual beat - Rekordbox's own PQTZ grid, or Mix Trainer's equivalent export), never a single interval
    // extrapolated from the first two beats: a track whose real tempo drifts even slightly would make that
    // extrapolated grid visibly diverge from the true beat the further you get from the start of the track, while
    // the memory cues themselves (always snapped to a real beat, elsewhere) stayed correct - i.e. exactly the
    // "el grid queda desfasado" symptom this replaces. Only falls back to a synthetic constant-128bpm grid
    // anchored at t=0 when there's no real beat data yet at all (e.g. still loading) - a placeholder, not meant
    // to be accurate.
    const windowStart = currentTimeSeconds - playheadX / pxPerSec
    const windowEnd = currentTimeSeconds + (cssWidth - playheadX) / pxPerSec
    const drawGridLine = (n: number, bt: number) => {
      const x = playheadX + (bt - currentTimeSeconds) * pxPerSec
      if (x < 0 || x > cssWidth) return
      const isBar = n % 4 === 0
      ctx.strokeStyle = isBar ? 'rgba(255,255,255,0.35)' : 'rgba(255,255,255,0.1)'
      ctx.lineWidth = 1
      ctx.beginPath()
      ctx.moveTo(x + 0.5, 0)
      ctx.lineTo(x + 0.5, waveHeight)
      ctx.stroke()
      if (isBar) {
        const barNum = n / 4
        if (barNum > 0 && barNum % 4 === 0) {
          ctx.fillStyle = 'rgba(255,255,255,0.55)'
          ctx.font = '10px monospace'
          ctx.fillText(String(barNum), x + 3, 11)
        }
      }
    }
    if (beatTimes.length > 1) {
      let lo = 0
      let hi = beatTimes.length
      while (lo < hi) {
        const mid = (lo + hi) >> 1
        if ((beatTimes[mid] ?? 0) < windowStart) lo = mid + 1
        else hi = mid
      }
      for (let n = Math.max(0, lo - 1); n < beatTimes.length && (beatTimes[n] ?? 0) <= windowEnd; n += 1) drawGridLine(n, beatTimes[n] ?? 0)
    } else {
      const beatDur = 60 / 128
      const firstBeatIndex = Math.floor(windowStart / beatDur) - 1
      for (let n = Math.max(0, firstBeatIndex); n * beatDur <= windowEnd + beatDur; n += 1) drawGridLine(n, n * beatDur)
    }

    if (real && mode === 'threeBand') {
      // PWV7: real [low, mid, high] one-byte columns (raw values and byte
      // order untouched). REKORDBOX_VISUAL_APPROXIMATION weighting is
      // unchanged (rekordboxVisualApproximation.ts) - only the GEOMETRY
      // below changed (2026-09-18 visual pass): the near/zoomed waveform
      // is now drawn as a real CDJ-3000-style MIRROR - the same cumulative
      // low/mid/high stack, but as symmetric distances from the center
      // line (midY) instead of a single-sided block growing from the
      // bottom of the wave area. CDJOverview.tsx's own long overview strip
      // is untouched - it keeps its separate, bottom-anchored
      // drawStackedBand exactly as before.
      // 2026-09-18 second visual pass: composition changed from CUMULATIVE
      // stacking (lowDist=low, midDist=low+mid, highDist=low+mid+high) to
      // INDEPENDENT per-band heights. The cumulative version made mid/high
      // visually meaningless whenever low was loud - a strong low band
      // pushed mid/high's ring out to a huge radius where their OWN
      // (possibly large) weighted height was still just a thin sliver
      // added on top, rather than reflecting their own amplitude. Each
      // band below is now its own independent mirrored envelope, from the
      // center line out to ITS OWN weighted height - same real PWV7
      // samples, same REKORDBOX_VISUAL_APPROXIMATION_WEIGHTS (still the
      // only real-data-grounded relative-importance calibration this
      // project has - low=2.0/mid=0.7/high=0.5 - just applied per-band now
      // instead of to a shared cumulative sum), same DETAIL_3BAND_GAIN.
      // Drawn back-to-front (low, then mid, then high) so a loud high or
      // mid always remains visible as its own shape on top, instead of
      // being reduced to an outer ring's thickness.
      const maxH = waveHeight / 2 - 3 // half-height budget, mirrored
      const { low, mid, high, resolutionHz, n } = real.threeBandDetail
      const duration = n / resolutionHz
      const W = REKORDBOX_VISUAL_APPROXIMATION_WEIGHTS
      const lowH = new Float64Array(cssWidth)
      const midH = new Float64Array(cssWidth)
      const highH = new Float64Array(cssWidth)
      for (let x = 0; x < cssWidth; x += 1) {
        const t = currentTimeSeconds + (x - playheadX) / pxPerSec
        lowH[x] = Math.min(maxH, (sampleRealScalar(low, resolutionHz, duration, t) / 255) * W.low * DETAIL_3BAND_GAIN * maxH)
        midH[x] = Math.min(maxH, (sampleRealScalar(mid, resolutionHz, duration, t) / 255) * W.mid * DETAIL_3BAND_GAIN * maxH)
        highH[x] = Math.min(maxH, (sampleRealScalar(high, resolutionHz, duration, t) / 255) * W.high * DETAIL_3BAND_GAIN * maxH)
      }
      drawEnvelope(ctx, lowH, lowH, midY, '#0a53ff') // LOW: wide base, own amplitude
      drawEnvelope(ctx, midH, midH, midY, '#ff8c00') // MID: own amplitude, independent of low
      drawEnvelope(ctx, highH, highH, midY, '#ffffff') // HIGH: own amplitude - visible as spikes/detail even when low/mid are quiet
      drawBandEdge(ctx, highH, midY, 'rgba(255,255,255,0.35)') // thin lit outline on the high band only - fine/detailed look, not a flat block

      // Center separator: real CDJ near-waveforms read as two clearly
      // distinct mirrored halves, not one continuous blob - a faint line
      // at the fold is what sells that at a glance.
      ctx.strokeStyle = 'rgba(255,255,255,0.12)'
      ctx.lineWidth = 1
      ctx.beginPath()
      ctx.moveTo(0, midY + 0.5)
      ctx.lineTo(cssWidth, midY + 0.5)
      ctx.stroke()
    } else if (real && (mode === 'rgb' || mode === 'blue')) {
      const maxH = waveHeight / 2 - 3
      const heightPx = new Float64Array(cssWidth)
      const colorCss = new Array<string>(cssWidth)

      if (mode === 'rgb') {
        const { height, colorRaw, resolutionHz, n } = real.rgbDetail
        const duration = n / resolutionHz
        for (let x = 0; x < cssWidth; x += 1) {
          const t = currentTimeSeconds + (x - playheadX) / pxPerSec
          const h = sampleRealScalar(height, resolutionHz, duration, t)
          const [r, g, b] = sampleRealColor(colorRaw, resolutionHz, duration, t)
          heightPx[x] = gain(h, mode) * maxH
          const norm = (v: number) => Math.round((Math.max(0, Math.min(14, v)) / 14) * 255)
          colorCss[x] = `rgb(${norm(r)},${norm(g)},${norm(b)})`
        }
      } else {
        const { heightRaw, brightnessRaw, resolutionHz, n } = real.blueDetail
        const duration = n / resolutionHz
        const base = [40, 130, 235]
        const bright = [200, 230, 255]
        for (let x = 0; x < cssWidth; x += 1) {
          const t = currentTimeSeconds + (x - playheadX) / pxPerSec
          const h = sampleRealScalar(heightRaw, resolutionHz, duration, t) / 31
          const br = sampleRealScalar(brightnessRaw, resolutionHz, duration, t) / 7
          heightPx[x] = gain(h, mode) * maxH
          const mix = (i: number) => Math.round((base[i] ?? 0) + ((bright[i] ?? 0) - (base[i] ?? 0)) * br)
          colorCss[x] = `rgb(${mix(0)},${mix(1)},${mix(2)})`
        }
      }
      drawColoredEnvelope(ctx, heightPx, colorCss, midY)
    } else {
      // Synthetic mock fallback (no real export for this track/mode yet).
      const maxH = waveHeight / 2 - 3
      const bands: Array<'low' | 'mid' | 'high'> = ['low', 'mid', 'high']
      const up = { low: new Float64Array(cssWidth), mid: new Float64Array(cssWidth), high: new Float64Array(cssWidth) }
      const down = { low: new Float64Array(cssWidth), mid: new Float64Array(cssWidth), high: new Float64Array(cssWidth) }
      for (let x = 0; x < cssWidth; x += 1) {
        const t = currentTimeSeconds + (x - playheadX) / pxPerSec
        for (const band of bands) {
          up[band][x] = source.sample(band, 'up', t) * maxH
          down[band][x] = source.sample(band, 'down', t) * maxH
        }
      }
      const colors = skinColors(mode)
      drawEnvelope(ctx, up.low, down.low, midY, colors.low)
      drawEnvelope(ctx, up.mid, down.mid, midY, colors.mid)
      drawEnvelope(ctx, up.high, down.high, midY, colors.high)
    }

    // phrase/structure strip (mock segments regardless of data source - not
    // part of this pass's scope)
    for (const segment of phraseSegments) {
      const windowStart = currentTimeSeconds - playheadX / pxPerSec
      const windowEnd = currentTimeSeconds + (cssWidth - playheadX) / pxPerSec
      if (segment.endSeconds < windowStart || segment.startSeconds > windowEnd) continue
      const x0 = playheadX + (segment.startSeconds - currentTimeSeconds) * pxPerSec
      const x1 = playheadX + (segment.endSeconds - currentTimeSeconds) * pxPerSec
      ctx.fillStyle = segment.color
      ctx.globalAlpha = 0.85
      ctx.fillRect(Math.max(0, x0), waveHeight, Math.max(1, Math.min(cssWidth, x1) - Math.max(0, x0) - 1), phraseStripHeight)
      ctx.globalAlpha = 1
    }

    if (!minimal) {
      // playhead
      ctx.strokeStyle = PLAYHEAD_COLOR
      ctx.lineWidth = 2
      ctx.beginPath()
      ctx.moveTo(playheadX, 0)
      ctx.lineTo(playheadX, waveHeight)
      ctx.stroke()
    }

    // fixed markers (e.g. Mix Trainer question A/B) - only drawn if within
    // the current zoomed window; CDJOverview always shows both regardless
    // of distance.
    if (markers) {
      for (const marker of markers) {
        const x = playheadX + (marker.timeSeconds - currentTimeSeconds) * pxPerSec
        if (x < 0 || x > cssWidth) continue
        drawMarker(ctx, x, waveHeight, marker)
      }
    }
  }, [source, real, currentTimeSeconds, beatTimes, phraseSegments, mode, pxPerSecond, playheadRatio, markers, minimal, spans])

  return <canvas ref={canvasRef} className="cdj-waveform-canvas" />
}
