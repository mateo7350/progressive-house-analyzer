// The marks of a waveform, the way Rekordbox draws them: in a strip ABOVE the drawing, never a line across it. A section
// is a square with its letter, a memory cue a small triangle pointing down. The waveform below is drawn exactly as before.
import type { PointerEvent } from 'react'
import { waveMarker } from '../app/theme'
import type { Marker } from './markers'
import { MARK_STRIP_HEIGHT } from './markStripHeight'

const SQUARE = 11

function Mark({ marker, left }: { marker: Marker; left: string }) {
  const place = { position: 'absolute', left, transform: 'translateX(-50%)' } as const
  if (marker.shape === 'section') {
    return (
      <span data-mark="section" data-mark-letter={marker.letter} style={{ ...place, top: 1, width: SQUARE, height: SQUARE, borderRadius: 1, background: marker.color, color: waveMarker.onSectionLight, fontSize: 9, fontWeight: 800, lineHeight: `${SQUARE}px`, textAlign: 'center', boxShadow: marker.selected ? `0 0 0 1.5px ${waveMarker.position}` : undefined }}>
        {marker.letter}
      </span>
    )
  }
  return <span data-mark="cue" style={{ ...place, bottom: 0, width: 0, height: 0, borderLeft: '4.5px solid transparent', borderRight: '4.5px solid transparent', borderTop: `7px solid ${marker.color}` }} />
}

const strip = (height: number) => ({ position: 'relative', height, overflow: 'hidden', background: waveMarker.black, userSelect: 'none' }) as const

/** Over the full-track rail: the same time to width mapping as CDJOverview. `onPointer` makes touching a mark do what
 * touching the rail at that point does. */
export function OverviewMarks({ markers, durationSeconds, sections = false, onPointer }: {
  markers: Marker[]
  durationSeconds: number
  /** Room for the squares above the triangles. Fixed per screen, so nothing moves when the first mark appears. */
  sections?: boolean
  onPointer?: ((fracX: number, phase: 'down' | 'move' | 'up') => void) | undefined
}) {
  const report = (phase: 'down' | 'move' | 'up') => (e: PointerEvent<HTMLDivElement>) => {
    if (!onPointer || (phase === 'move' && e.buttons !== 1)) return
    if (phase === 'down') e.currentTarget.setPointerCapture(e.pointerId)
    if (phase === 'up' && e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
    const rect = e.currentTarget.getBoundingClientRect()
    onPointer(Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)), phase)
  }
  return (
    <div data-mark-strip style={{ ...strip(sections ? MARK_STRIP_HEIGHT.withSections : MARK_STRIP_HEIGHT.cues), touchAction: onPointer ? 'none' : undefined }} onPointerDown={report('down')} onPointerMove={report('move')} onPointerUp={report('up')}>
      {durationSeconds > 0 && markers.filter((m) => m.shape).map((m, i) => (
        // a mark at the very start or end stays whole
        <Mark key={i} marker={m} left={`clamp(${SQUARE / 2}px, ${(m.timeSeconds / durationSeconds) * 100}%, calc(100% - ${SQUARE / 2}px))`} />
      ))}
    </div>
  )
}

/** Over the zoomed rail: the same time to pixel mapping as CDJWaveform. The rail's own pointer handlers cover it. */
export function DetailMarks({ markers, currentTimeSeconds, pxPerSecond, playheadRatio, sections = false }: {
  markers: Marker[]
  currentTimeSeconds: number
  pxPerSecond: number
  playheadRatio: number
  sections?: boolean
}) {
  return (
    <div data-mark-strip style={strip(sections ? MARK_STRIP_HEIGHT.withSections : MARK_STRIP_HEIGHT.cues)}>
      {markers.filter((m) => m.shape).map((m, i) => (
        <Mark key={i} marker={m} left={`calc(${playheadRatio * 100}% + ${(m.timeSeconds - currentTimeSeconds) * pxPerSecond}px)`} />
      ))}
    </div>
  )
}
