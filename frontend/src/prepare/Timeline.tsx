// The track's waveform: Rekordbox's own 3-band rails (dj-ui/CDJWaveform on top, dj-ui/CDJOverview below - never rewritten
// here) with the grid, the cues, the stretch a question is about and, while marking, the five sections.
import { useEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import { colors, REKORDBOX_COLOR_HEX, SECTION_GREY, waveMarker } from '../app/theme'
import CDJWaveform from '../dj-ui/CDJWaveform'
import CDJOverview from '../dj-ui/CDJOverview'
import { DetailMarks, OverviewMarks } from '../dj-ui/MarkStrip'
import { MARK_STRIP_HEIGHT } from '../dj-ui/markStripHeight'
import { silentWaveformSource, toRealTrackWaveform } from './reviewWaveformAdapter'
import { audibleMarker, cdjDetailDragMs, cdjDetailMsAtX, cueMarkers, cueSectionSpans, gridMarkers, overviewMsAtFrac, sectionBands, type ReviewPreview, type ThreeBandWaveform, type WaveformMarker } from './reviewLogic'
import { T } from '../texts'

/** A translucent block over both waveform rails. */
export type RailSpan = { startSeconds: number; endSeconds: number; color: string; opacity: number }

// A plain "(?)" that shows explanatory text only when touched (click to open, click outside or again to close) -
// 2026-10-11 redesign of "Corregir cues": keeps help text (how to read the waveform, what the dashed lines mean,
// why a cue is suggested for trimming) out of the screen by default instead of fixed boilerplate taking up room.
function HelpIcon({ label, children, align = 'right' }: { label: string; children: ReactNode; align?: 'left' | 'right' }) {
  const [open, setOpen] = useState(false)
  const boxRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => { if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])
  return (
    <div ref={boxRef} style={{ position: 'relative', display: 'inline-block' }}>
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        style={{ width: 17, height: 17, borderRadius: '50%', border: `1px solid ${colors.buttonBorder}`, background: 'transparent', color: colors.textFaint, fontSize: 10.5, lineHeight: '15px', cursor: 'pointer', padding: 0 }}
      >
        ?
      </button>
      {open && (
        <div
          role="tooltip"
          style={{
            position: 'absolute', zIndex: 20, top: 22, [align]: 0, width: 260, padding: '8px 10px', borderRadius: 8,
            background: colors.card, border: `1px solid ${colors.cardBorder}`, boxShadow: `0 4px 16px ${colors.shadow}`,
            fontSize: 11, lineHeight: 1.6, color: colors.textDim,
          }}
        >
          {children}
        </div>
      )}
    </div>
  )
}

export function swatch(label: string | null) {
  const key = (label ?? '').toLowerCase().replace('aquamarine', 'aqua')
  return REKORDBOX_COLOR_HEX[key] ?? colors.buttonBorder
}

// ------------------------------------------------------------------ timeline: real Rekordbox-style waveform
// Reuses dj-ui/CDJWaveform.tsx (zoomed detail rail, on top) + dj-ui/CDJOverview.tsx (full-track rail, below) -
// the SAME renderer Mix Trainer already uses, never rewritten here. "Para revisar"'s own data (cached peaks, the
// PQTZ grid, the cues) is only ever turned into the plain shapes those two components already know how to draw -
// see reviewWaveformAdapter.ts (RealTrackWaveform) and reviewLogic.ts (Marker points, mode='threeBand' for both).
const CDJ_PX_PER_SECOND = 55
const CDJ_PLAYHEAD_RATIO = 0.27

export default function Timeline({ entryKey, trackName, preview, phase, threeBand, currentTimeSeconds, onSeek, focusSpans, sections, overviewOnly = false }: {
  entryKey: string
  trackName: string
  preview: Pick<ReviewPreview, 'grid' | 'after' | 'firstAudibleMs'>
  /** Which grid pulse is the bar start, as an old stored correction left it (0 = Rekordbox's own). */
  phase: number
  /** REAL Rekordbox 3-band waveform (PWV6/PWV7 via pyrekordbox) - what this actually draws. Null while still
   * loading; once loaded, `available: false` means Rekordbox hasn't generated that analysis for this track yet -
   * shown as a plain note below, never a fabricated band. */
  threeBand: ThreeBandWaveform | null
  /** Only the whole-track rail, with the cues: the screens that show the result. */
  overviewOnly?: boolean
  /** CueAudioPlayer's current position in absolute track seconds - both rails follow this as their live playhead. */
  currentTimeSeconds: number
  /** Clicking either rail calls this with the clicked ms - wired to CueAudioPlayer.seekTo in ReviewDetail. */
  onSeek?: (ms: number) => void
  /** The stretch a question is about: one bright span on both rails, over the plain cue-section display. */
  focusSpans?: RailSpan[]
  /** While marking: the 5 named bands in neutral greys (instead of the cues' colour blocks - the cue MARKERS stay) and a square with
   * its letter at each marked transition. Undefined = the waveform is exactly what it always was. */
  sections?: { bands: ReturnType<typeof sectionBands>; marks: Array<{ ms: number; letter: string }> }
}) {
  const real = useMemo(() => toRealTrackWaveform(entryKey, trackName, threeBand), [entryKey, trackName, threeBand])
  const source = useMemo(() => silentWaveformSource(real.meta.durationSeconds || 1), [real])
  const durationMs = real.meta.durationSeconds * 1000

  const gridMks = useMemo(() => gridMarkers(preview.grid, phase, currentTimeSeconds), [preview.grid, phase, currentTimeSeconds])
  const cueMks = useMemo(() => cueMarkers(preview.after, swatch, null), [preview.after])
  // Each cue's section as a translucent block over the waveform (display only - no click/drag on it yet).
  const sectionSpans = useMemo(() => cueSectionSpans(preview.after, swatch, durationMs > 0 ? durationMs : null), [preview.after, durationMs])
  const audibleMks = useMemo(() => audibleMarker(preview.firstAudibleMs, waveMarker.audible), [preview.firstAudibleMs])
  // CDJWaveform draws its own white playhead BEFORE the markers, so a bar accent (or cue) at the same x covered it
  // completely. The same white line again as the LAST marker keeps "where the audio is now" on top of everything.
  const sectionSpans2 = useMemo(() => (sections ? sections.bands.filter((b) => b.grey !== null).map((b) => ({ startSeconds: b.startMs / 1000, endSeconds: b.endMs / 1000, color: b.grey as string, opacity: 0.34 })) : null), [sections])
  const sectionMks = useMemo((): WaveformMarker[] => (sections ? sections.marks.map(({ ms, letter }) => ({ timeSeconds: ms / 1000, label: '', color: waveMarker.section, shape: 'section' as const, letter })) : []), [sections])
  const positionMks = useMemo(() => [{ timeSeconds: currentTimeSeconds, label: '', color: waveMarker.position, style: 'solid' as const, glow: 4 }], [currentTimeSeconds])

  // Drag-to-scrub (point 1): a continuous gesture, not just a click. The tap itself (pointerdown) still jumps to
  // the clicked point, same as before (cdjDetailMsAtX, playhead-relative). Once dragging, though, every further
  // move is purely cumulative distance from THAT tap point (cdjDetailDragMs) - NOT re-anchored to the fixed
  // playhead pixel on every move like the tap is. Anchoring every move to the playhead produced a "pivot point"
  // right where the cursor crossed it mid-drag (direction/rate visibly changed there) - a real jog-wheel drag has
  // no such anchor, only how far you've moved since you grabbed it. dragStartRef captures the computed tap target
  // (not the live currentTimeSeconds prop) so the drag's baseline is correct even before React re-renders.
  const dragStartRef = useRef<{ x: number; ms: number } | null>(null)
  const handleDetailPointerDown = onSeek ? (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId)
    const rect = e.currentTarget.getBoundingClientRect()
    const targetMs = cdjDetailMsAtX(e.clientX - rect.left, rect.width, currentTimeSeconds, CDJ_PX_PER_SECOND, CDJ_PLAYHEAD_RATIO)
    dragStartRef.current = { x: e.clientX, ms: targetMs }
    onSeek(targetMs)
  } : undefined
  const handleDetailPointerMove = onSeek ? (e: PointerEvent<HTMLDivElement>) => {
    if (e.buttons !== 1) return // only while actually dragging (mirrors CDJOverview's own onPointerMove gate)
    if (!dragStartRef.current) return
    onSeek(cdjDetailDragMs(dragStartRef.current.ms, e.clientX - dragStartRef.current.x, CDJ_PX_PER_SECOND))
  } : undefined
  const handleDetailPointerUp = onSeek ? (e: PointerEvent<HTMLDivElement>) => {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
    dragStartRef.current = null
  } : undefined
  // CDJOverview already reports 'down'/'move'/'up' with its own pointer-capture drag handling (gated on the
  // primary button, same as above) - acting on every phase here (not just 'up') is what turns its existing click
  // support into the same continuous drag-to-scrub.
  const handleOverviewPointer = onSeek && durationMs > 0 ? (frac: number) => {
    onSeek(overviewMsAtFrac(frac, durationMs))
  } : undefined

  const stripHeight = sections ? MARK_STRIP_HEIGHT.withSections : MARK_STRIP_HEIGHT.cues

  return (
    <div style={{ marginBottom: 12 }}>
      {!overviewOnly && <>
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 4 }}>
        <HelpIcon label={T.prepare.reviewSection.comoLeerLaFormaDe}>
          {T.prepare.reviewSection.arribaZoomConLaGrilla}
          <br /><br />
          {T.prepare.reviewSection.lineaPunteadaNaranjaPrimerSonido}
        </HelpIcon>
      </div>
      {threeBand !== null && !threeBand.available && (
        <div style={{ fontSize: 10.5, color: colors.textDim, marginBottom: 4 }}>
          {T.prepare.reviewSection.rekordboxTodaviaNoGeneroEl}
        </div>
      )}
      <div
        data-rail="detail"
        onPointerDown={handleDetailPointerDown}
        onPointerMove={handleDetailPointerMove}
        onPointerUp={handleDetailPointerUp}
        style={{ height: 110 + stripHeight, cursor: onSeek ? 'grab' : 'default', touchAction: 'none', border: `1px solid ${colors.cardBorder}`, borderRadius: 8, overflow: 'hidden' }}
      >
        <DetailMarks markers={[...cueMks, ...sectionMks]} sections={!!sections} currentTimeSeconds={currentTimeSeconds} pxPerSecond={CDJ_PX_PER_SECOND} playheadRatio={CDJ_PLAYHEAD_RATIO} />
        <div style={{ height: 110 }}>
        <CDJWaveform
          source={source}
          real={real}
          currentTimeSeconds={currentTimeSeconds}
          beatTimes={preview.grid.map(([ms]) => ms / 1000)}
          phraseSegments={[]}
          mode="threeBand"
          pxPerSecond={CDJ_PX_PER_SECOND}
          playheadRatio={CDJ_PLAYHEAD_RATIO}
          markers={[...gridMks, ...cueMks, ...sectionMks, ...audibleMks, ...positionMks]}
          spans={sectionSpans2 ?? (focusSpans ? [...sectionSpans, ...focusSpans] : sectionSpans)}
        />
        </div>
      </div>
      <div style={{ height: 6 }} />
      </>}
      <div data-rail="overview" data-highlight={focusSpans?.map((s) => s.color).join(' ')} style={{ height: 64 + stripHeight, border: `1px solid ${colors.cardBorder}`, borderRadius: 8, overflow: 'hidden' }}>
        <OverviewMarks markers={[...cueMks, ...sectionMks]} sections={!!sections} durationSeconds={real.meta.durationSeconds} onPointer={handleOverviewPointer} />
        <div style={{ height: 64 }}>
        <CDJOverview
          source={source}
          real={real}
          currentTimeSeconds={currentTimeSeconds}
          mode="threeBand"
          pxPerSecond={CDJ_PX_PER_SECOND}
          playheadRatio={CDJ_PLAYHEAD_RATIO}
          markers={[...cueMks, ...sectionMks, ...audibleMks]}
          onOverviewPointer={handleOverviewPointer}
          spans={sectionSpans2 ?? focusSpans}
        />
        </div>
      </div>
      {sections && durationMs > 0 && (
        // the named bands, to the same scale as the full-track rail right above (the canvas draws no text)
        <div data-sections-strip style={{ position: 'relative', height: 18, marginTop: 3, borderRadius: 4, overflow: 'hidden', background: colors.stripEmpty, border: `2px solid ${colors.stripBase}` }}>
          {sections.bands.map((b, i) => (
            <div key={i} title={b.name ?? T.prepare.reviewSection.sinNombreFaltaMarcarUna} style={{ position: 'absolute', top: 0, bottom: 0, left: `${(b.startMs / durationMs) * 100}%`, width: `${((b.endMs - b.startMs) / durationMs) * 100}%`, background: b.grey ?? 'transparent', opacity: 0.85, color: b.grey && b.grey !== SECTION_GREY[2] ? waveMarker.onSectionLight : waveMarker.onSectionDark, fontSize: 10.5, fontWeight: 700, lineHeight: '18px', paddingLeft: 5, whiteSpace: 'nowrap', overflow: 'hidden', borderLeft: i > 0 ? `1px solid ${waveMarker.sectionEdge}` : undefined }}>
              {b.name ?? ''}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
