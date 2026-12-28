import { useEffect, useRef, type PointerEvent } from 'react'
import { skinColors, type WaveformSource } from './waveformSource'
import { SPAN_DEFAULT_OPACITY, type WaveformMode, type WaveformSpan } from './CDJWaveform'
import type { RealTrackWaveform } from '../data/realWaveformData'
import { REKORDBOX_VISUAL_APPROXIMATION_WEIGHTS } from './rekordboxVisualApproximation'
import type { Marker } from './markers'

interface CDJOverviewProps {
  source: WaveformSource
  real: RealTrackWaveform | null
  currentTimeSeconds: number
  mode: WaveformMode
  pxPerSecond: number
  playheadRatio: number
  /** Optional fixed points (e.g. Mix Trainer question A/B). Unlike
   * CDJWaveform's markers, these are always visible here since the
   * overview always spans the full track regardless of distance. */
  markers?: Marker[]
  /** When true, hides the live-playback decorations (playhead line,
   * played-region dim overlay, zoomed-viewport rectangle) that don't mean
   * anything in a static question screen. Defaults to false so cdj-poc.html
   * (the dual-deck POC) is completely unaffected. */
  minimal?: boolean
  /** Optional pointer handler (Mix Trainer GAME 2: Pivot Match's click+drag
   * beat selection) - reports the pointer's fraction of the canvas width
   * (0..1) on 'down'/'move'/'up', using the exact same x/w mapping this
   * component already uses internally to draw. Purely functional wiring;
   * does not affect rendering. Pointer capture is handled here so drag
   * keeps working if the pointer strays slightly outside the canvas.
   * Undefined for cdj-poc.html and quadrature-count-poc.html (unaffected). */
  onOverviewPointer?: (fracX: number, phase: 'down' | 'move' | 'up') => void
  /** Optional translucent time ranges (e.g. Para revisar's quadratures in "Editar cuadraturas"), painted over the
   * waveform area right after the background, BEHIND the solid waveform and everything else. Omitted/empty =
   * nothing is drawn and every existing caller (Mix Trainer, cdj-poc) renders exactly as before. */
  spans?: WaveformSpan[]
}

/** Marker: a vertical guide line only - no badge, no letter, no structural
 * label. Dashed unless `marker.style === 'solid'` (default preserves every
 * pre-existing marker's look exactly - deliberately less visually heavy
 * than a solid line + badge so it reads as a guide, not a UI control). */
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

/** Continuous unipolar (baseline-anchored) fill - ported from the Claude
 * Design export's drawUnipolar. One filled path per band, not bars. */
function drawUnipolar(ctx: CanvasRenderingContext2D, heights: Float64Array, baseline: number, color: string) {
  const w = heights.length
  if (w < 2) return
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.moveTo(0, baseline - (heights[0] ?? 0))
  for (let x = 1; x < w; x += 1) ctx.lineTo(x, baseline - (heights[x] ?? 0))
  ctx.lineTo(w - 1, baseline)
  ctx.lineTo(0, baseline)
  ctx.closePath()
  ctx.fill()
}

/** One band of a stacked-area chart: a continuous ribbon between two
 * y-curves (bottomY, further from the top; topY, closer to the top). Used
 * for the cumulative-stacked 3-band diagnostic - each band's real value
 * controls its own THICKNESS within the stack, not an absolute height from
 * a shared baseline. */
function drawStackedBand(ctx: CanvasRenderingContext2D, bottomY: Float64Array, topY: Float64Array, color: string) {
  const w = bottomY.length
  if (w < 2) return
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.moveTo(0, topY[0] ?? 0)
  for (let x = 1; x < w; x += 1) ctx.lineTo(x, topY[x] ?? 0)
  for (let x = w - 1; x >= 0; x -= 1) ctx.lineTo(x, bottomY[x] ?? 0)
  ctx.closePath()
  ctx.fill()
}

const REAL_HEIGHT_MAX = 127 // PWV4 heights are packed 7-bit fields (0..127), per pyrekordbox's own decode

// Same display-only gain as the zoomed view (CDJWaveform.tsx), calibrated
// per mode for the same reason: PWV4 (blue/rgb overview) has taller real
// peaks relative to its own ceiling than PWV6 (3-band overview) does.
const VISUAL_GAIN: Record<WaveformMode, number> = { blue: 1.8, rgb: 1.8, threeBand: 3.6 }
function gain(unit: number, mode: WaveformMode): number {
  return Math.min(1, unit * VISUAL_GAIN[mode])
}

// Global vertical gain for the 3-band overview's stacked renderer, applied
// identically to all three bands AFTER their REKORDBOX_VISUAL_APPROXIMATION
// weights. Recalibrated so the combined (weighted) stack fills most of the
// canvas at typical levels without permanently clipping (max observed
// weighted-stack unit on Escape Velocity's real PWV6 data is ~0.49; this
// gain brings that close to, but not over, the top of the drawable area).
const OVERVIEW_3BAND_GAIN = 2.0

export default function CDJOverview({ source, real, currentTimeSeconds, mode, pxPerSecond, playheadRatio, markers, minimal, onOverviewPointer, spans }: CDJOverviewProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = window.devicePixelRatio || 1
    const rect = canvas.getBoundingClientRect()
    const w = Math.max(1, Math.floor(rect.width))
    const h = Math.max(1, Math.floor(rect.height))
    const pxW = Math.max(1, Math.floor(w * dpr))
    const pxH = Math.max(1, Math.floor(h * dpr))
    if (canvas.width !== pxW) canvas.width = pxW
    if (canvas.height !== pxH) canvas.height = pxH
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

    ctx.fillStyle = '#050607'
    ctx.fillRect(0, 0, w, h)

    const baseline = h - 18
    const maxH = h - 22
    const duration = real ? real.meta.durationSeconds : source.durationSeconds

    // optional spans: translucent blocks over the waveform area, drawn first (just over the background) so the solid
    // waveform, the time axis and every marker stay on top. No spans -> this loop never runs.
    if (spans && spans.length && duration > 0) {
      for (const span of spans) {
        const x0 = Math.max(0, (span.startSeconds / duration) * w)
        const x1 = Math.min(w, (span.endSeconds / duration) * w)
        if (x1 <= x0) continue
        ctx.globalAlpha = Math.max(0, Math.min(1, span.opacity ?? SPAN_DEFAULT_OPACITY))
        ctx.fillStyle = span.color
        ctx.fillRect(x0, 0, x1 - x0, baseline)
      }
      ctx.globalAlpha = 1
    }

    if (real && mode === 'threeBand') {
      // PWV6: 1200 fixed buckets, real [low, mid, high] one-byte columns
      // (raw values and byte order untouched). REKORDBOX_VISUAL_APPROXIMATION:
      // each band is multiplied by its own fixed weight (W_LOW > W_MID >
      // W_HIGH, see rekordboxVisualApproximation.ts) before stacking -
      // this is OUR visual calibration, not Pioneer's confirmed formula.
      // Cumulative STACKED bands, not independent envelopes from a shared
      // baseline - each weighted value controls its own THICKNESS:
      //   blue:   baseline           -> baseline - low_h
      //   orange: baseline - low_h   -> baseline - low_h - mid_h
      //   white:  baseline-low_h-mid_h -> baseline-low_h-mid_h-high_h
      // Solid colors, no alpha. Total stack is clipped to the canvas
      // height if it would overflow.
      const { n, low: lowRaw, mid: midRaw, high: highRaw } = real.threeBandPreview
      const W = REKORDBOX_VISUAL_APPROXIMATION_WEIGHTS
      const lowTop = new Float64Array(w)
      const midTop = new Float64Array(w)
      const highTop = new Float64Array(w)
      for (let x = 0; x < w; x += 1) {
        const bucket = Math.min(n - 1, Math.floor((x / w) * n))
        const lowH = ((lowRaw[bucket] ?? 0) / 255) * W.low * OVERVIEW_3BAND_GAIN * maxH
        const midH = ((midRaw[bucket] ?? 0) / 255) * W.mid * OVERVIEW_3BAND_GAIN * maxH
        const highH = ((highRaw[bucket] ?? 0) / 255) * W.high * OVERVIEW_3BAND_GAIN * maxH
        const cumLow = Math.min(maxH, lowH)
        const cumMid = Math.min(maxH, cumLow + midH)
        const cumHigh = Math.min(maxH, cumMid + highH)
        lowTop[x] = baseline - cumLow
        midTop[x] = baseline - cumMid
        highTop[x] = baseline - cumHigh
      }
      const baselineRow = new Float64Array(w).fill(baseline)
      drawStackedBand(ctx, baselineRow, lowTop, '#0a53ff') // LOW: base thickness
      drawStackedBand(ctx, lowTop, midTop, '#ff8c00') // MID: thickness stacked on top of low
      drawStackedBand(ctx, midTop, highTop, '#ffffff') // HIGH: thickness stacked on top of mid
    } else if (real) {
      const { n, frontHeightRaw, frontColorRaw } = real.overviewPreview
      const heightPx = new Float64Array(w)
      const colorCss = new Array<string>(w)
      for (let x = 0; x < w; x += 1) {
        const bucket = Math.min(n - 1, Math.floor((x / w) * n))
        heightPx[x] = gain((frontHeightRaw[bucket] ?? 0) / REAL_HEIGHT_MAX, mode) * maxH
        if (mode === 'blue') {
          colorCss[x] = x * (n / w) <= (currentTimeSeconds / duration) * n ? '#3fb6ff' : '#1c4f75'
        } else {
          // Real PWV4 color per bucket (same [r,g,b] source as the zoomed
          // RGB view), not a hardcoded flat color.
          const norm = (v: number) => Math.round((Math.max(0, Math.min(160, v)) / 160) * 255)
          const r = norm(frontColorRaw[bucket * 3] ?? 0)
          const g = norm(frontColorRaw[bucket * 3 + 1] ?? 0)
          const b = norm(frontColorRaw[bucket * 3 + 2] ?? 0)
          colorCss[x] = `rgb(${r},${g},${b})`
        }
      }
      for (let x = 0; x < w; x += 1) {
        const hPx = heightPx[x] ?? 0
        ctx.fillStyle = colorCss[x] ?? '#000'
        ctx.fillRect(x, baseline - hPx, 1, hPx)
      }
    } else {
      const low = new Float64Array(w)
      const mid = new Float64Array(w)
      const high = new Float64Array(w)
      for (let x = 0; x < w; x += 1) {
        const t = (x / w) * duration
        low[x] = source.sample('low', 'up', t) * maxH
        mid[x] = source.sample('mid', 'up', t) * maxH
        high[x] = source.sample('high', 'up', t) * maxH
      }
      const colors = skinColors(mode)
      drawUnipolar(ctx, low, baseline, colors.low)
      drawUnipolar(ctx, mid, baseline, colors.mid)
      drawUnipolar(ctx, high, baseline, colors.high)
    }

    // time axis ticks/labels - ELAPSED time from the start of the track
    // (1:00, 2:00, ... matching what each part of the waveform is), not a
    // remaining-time countdown. Replica of the real CDJ overview axis:
    // a horizontal divider separates the waveform area from the tick
    // strip (30% thicker than the minute tick's own stroke), then, with a
    // visible gap below that divider (they must not touch), minute marks
    // are a thick, round-capped vertical bar immediately followed (to the
    // right) by the number; 30s marks are a thin, unlabeled tick of the
    // SAME length as the minute tick - only its stroke stays thin.
    const lineY = baseline
    const MINUTE_TICK_WIDTH = 3
    const DIVIDER_WIDTH = MINUTE_TICK_WIDTH * 1.3
    const TICK_GAP = 3
    const TICK_LENGTH = 10
    const tickTop = lineY + DIVIDER_WIDTH / 2 + TICK_GAP

    ctx.strokeStyle = 'rgba(240,242,245,1)'
    ctx.lineWidth = DIVIDER_WIDTH
    ctx.beginPath()
    ctx.moveTo(0, lineY)
    ctx.lineTo(w, lineY)
    ctx.stroke()

    ctx.textAlign = 'left'
    ctx.lineCap = 'round'
    for (let sec = 30; sec <= duration; sec += 30) {
      const x = (sec / duration) * w
      if (x > w) break
      const isMinuteMark = sec % 60 === 0
      ctx.strokeStyle = isMinuteMark ? 'rgba(240,242,245,1)' : 'rgba(220,222,226,0.5)'
      ctx.lineWidth = isMinuteMark ? MINUTE_TICK_WIDTH : 1.5
      ctx.beginPath()
      ctx.moveTo(x, tickTop)
      ctx.lineTo(x, tickTop + TICK_LENGTH)
      ctx.stroke()
      if (isMinuteMark) {
        ctx.font = 'bold 11px "Arial Rounded MT Bold", Arial, sans-serif'
        ctx.textBaseline = 'middle'
        ctx.fillStyle = 'rgba(240,242,245,1)'
        ctx.fillText(`${sec / 60}:00`, x + 5, tickTop + TICK_LENGTH / 2)
        ctx.textBaseline = 'alphabetic'
      }
    }
    ctx.lineCap = 'butt'
    ctx.textAlign = 'left'

    const playedX = (currentTimeSeconds / duration) * w
    if (!minimal) {
      // played-region dim overlay (everything after the playhead is dimmed,
      // matching the reference: the overview shows the whole track, with
      // only what's still ahead visually receding)
      ctx.fillStyle = 'rgba(5,6,7,0.5)'
      ctx.fillRect(playedX, 0, w - playedX, h)

      // playhead
      ctx.strokeStyle = '#ffffff'
      ctx.lineWidth = 1.5
      ctx.beginPath()
      ctx.moveTo(playedX, 0)
      ctx.lineTo(playedX, h)
      ctx.stroke()
    }

    // fixed markers (e.g. Mix Trainer question A/B) - always visible here
    // since this view always spans the whole track.
    if (markers) {
      for (const marker of markers) {
        const x = Math.max(0, Math.min(w, (marker.timeSeconds / duration) * w))
        if (!marker.shape) drawMarker(ctx, x, h, marker)
      }
    }
  }, [source, real, currentTimeSeconds, mode, pxPerSecond, playheadRatio, markers, minimal, spans])

  function fracFromEvent(e: PointerEvent<HTMLCanvasElement>): number {
    const rect = e.currentTarget.getBoundingClientRect()
    return Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
  }

  function handlePointerDown(e: PointerEvent<HTMLCanvasElement>) {
    if (!onOverviewPointer) return
    e.currentTarget.setPointerCapture(e.pointerId)
    onOverviewPointer(fracFromEvent(e), 'down')
  }

  function handlePointerMove(e: PointerEvent<HTMLCanvasElement>) {
    if (!onOverviewPointer) return
    if (e.buttons !== 1) return // only report while the primary button/touch is held (dragging)
    onOverviewPointer(fracFromEvent(e), 'move')
  }

  function handlePointerUp(e: PointerEvent<HTMLCanvasElement>) {
    if (!onOverviewPointer) return
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
    onOverviewPointer(fracFromEvent(e), 'up')
  }

  return (
    <canvas
      ref={canvasRef}
      className="cdj-overview-canvas"
      onPointerDown={onOverviewPointer ? handlePointerDown : undefined}
      onPointerMove={onOverviewPointer ? handlePointerMove : undefined}
      onPointerUp={onOverviewPointer ? handlePointerUp : undefined}
    />
  )
}
