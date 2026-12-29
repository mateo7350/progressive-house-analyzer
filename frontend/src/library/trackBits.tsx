// Small pieces the Library draws: the harmonic strip, stars, colour dots and the mark of the colour wheel.
import { ARC_RING, colors, dotEdge, REKORDBOX_COLOR_HEX } from '../app/theme'
import type { Segment } from './playlistView'
import { T } from '../texts'
import { colourWord } from '../prepare/writeScreenLogic'

export const hexOf = (name: string | null) => (name ? REKORDBOX_COLOR_HEX[name] : undefined) ?? colors.textFaint

export function Dot({ color, title }: { color: string | null; title?: string }) {
  if (!color) return <span style={{ color: colors.textFaint }}>—</span>
  return <span title={title ?? colourWord(color)} style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: hexOf(color), boxShadow: dotEdge, verticalAlign: 'middle' }} />
}

export function Stars({ rating }: { rating: number | null }) {
  return <span style={{ color: rating ? colors.text : colors.textFaint, fontSize: 11, whiteSpace: 'nowrap' }}>{rating ? '★'.repeat(rating) : '—'}</span>
}

/** The track's cue colours from start to end, to scale. Faded = PHA's cues, not yet written to Rekordbox. */
export function HarmonicStrip({ segments, durationSeconds, pending, height = 10 }: { segments: Segment[]; durationSeconds: number | null; pending: boolean; height?: number }) {
  const total = Math.max(durationSeconds ?? 0, segments.at(-1)?.endSeconds ?? 0)
  if (!segments.length || total <= 0) return <span style={{ color: colors.textFaint }}>—</span>
  return (
    <div
      data-harmonic-strip={pending ? 'pendiente' : 'rekordbox'}
      title={pending ? T.library.trackBits.cuesDePhaTodaviaSin : T.library.trackBits.memoryCuesEnRekordbox}
      style={{ position: 'relative', width: '100%', minWidth: 60, height, borderRadius: 2, overflow: 'hidden', background: colors.stripEmpty, border: `2px solid ${colors.stripBase}`, opacity: pending ? 0.72 : 1, outline: pending ? `1px dashed ${colors.textDim}` : undefined, outlineOffset: 1 }}
    >
      {segments.map((s, i) => (
        <div key={i} style={{ position: 'absolute', top: 0, bottom: 0, left: `${(s.startSeconds / total) * 100}%`, width: `${((s.endSeconds - s.startSeconds) / total) * 100}%`, background: hexOf(s.color) }} />
      ))}
    </div>
  )
}

/** A little ring of the six arcs: what opens «Qué significa cada color». */
export function ColorRingIcon() {
  return <span aria-hidden className="pha-color-ring" style={{ background: ARC_RING }} />
}
