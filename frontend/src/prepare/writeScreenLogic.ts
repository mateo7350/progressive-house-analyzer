// What «Listos para escribir» draws, worked out from what Python answered. Pure: nothing here decides what gets written.
import type { LoopKey, LoopWriteReport, WriteTrack } from '../api/reviewSchemas'
import { T } from '../texts'

const t = T.prepare.writeScreen

/** The cue colour of each loop playlist (Naranja, Amarillo, Celeste, Azul, Morado, Rojo; «Sin armonía» = Neutro). */
const LOOP_COLOURS = ['orange', 'yellow', 'aqua', 'blue', 'purple', 'red']
export const loopColour = (loop: LoopKey): string => (typeof loop === 'number' ? LOOP_COLOURS[loop] : undefined) ?? 'green'

const clockOf = (ms: number): string => {
  const s = Math.floor(ms / 1000)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

export const colourWord = (colour: string | null | undefined): string => (colour ? t.colores[colour] : undefined) ?? t.sinColor

export interface Segment { left: number; width: number; colour: string | null }

/** Each cue paints until the next one; `left` and `width` in % of the track. Before the first cue there is nothing. */
export function segments(strip: Array<{ ms: number; color: string | null }>, durationMs: number): Segment[] {
  const end = Math.max(durationMs, ...strip.map((c) => c.ms + 1))
  return strip.map((c, i) => ({ left: (c.ms / end) * 100, width: (((strip[i + 1]?.ms ?? end) - c.ms) / end) * 100, colour: c.color }))
}

/** A preview's cues as the strip's entries, with the colour names the write screen gets. */
export const previewStrip = (cues: Array<{ ms: number | null; color_label: string | null }>): Array<{ ms: number; color: string | null }> =>
  cues.filter((c) => c.ms !== null)
    .map((c) => ({ ms: c.ms as number, color: c.color_label?.toLowerCase().replace('aquamarine', 'aqua') ?? null }))
    .sort((a, b) => a.ms - b.ms)

/** A cue that was not there: none of its colour within a few bars. A phrase answer moves every cue a little, and a cue
 *  that only moved is the same cue. */
export const isNewCue = (cue: { ms: number; color: string | null }, before: ReadonlyArray<{ ms: number; color: string | null }>): boolean =>
  !before.some((b) => b.color === cue.color && Math.abs(b.ms - cue.ms) <= 8000)

const percentOf = (ms: number, durationMs: number): number => (durationMs > 0 ? Math.min(100, (ms / durationMs) * 100) : 0)

/** Where each section's name goes above its strip, in percent: at its mark, and pushed aside only as far as needed for
 *  two names never to sit on each other or run past the end (a name is taken to be about 1 % wide per letter). */
export function labelPlaces(sections: Array<{ name: string; ms: number }>, durationMs: number): Array<{ name: string; left: number }> {
  const wide = sections.map((s) => s.name.length + 1)
  const left = sections.map((s) => percentOf(s.ms, durationMs))
  for (let i = 1; i < left.length; i += 1) left[i] = Math.max(left[i]!, left[i - 1]! + wide[i - 1]!)
  for (let i = left.length - 1; i >= 0; i -= 1) left[i] = Math.max(0, Math.min(left[i]!, (left[i + 1] ?? 100) - wide[i]!))
  return sections.map((s, i) => ({ name: s.name, left: left[i]! }))
}

/** A track's row before Rekordbox has been read: its name and the colours of its saved plan. */
export function pendingRow(e: { key: string; contentId: string | null; name: string; durationMs?: number | null; planStrip?: Array<{ ms: number; color: string | null }> | null }): WriteTrack {
  const none = { strip: [], sections: [] }
  return { key: e.key, contentId: e.contentId ?? e.key, name: e.name, status: 'WOULD_WRITE', reasons: [], durationMs: e.durationMs ?? 0,
    kind: 'new', today: none, after: { strip: e.planStrip ?? [], sections: [] }, changes: [], sectionChanges: [], cueCount: 0, sectionCount: 0 }
}

/** The rows in the order they first appeared: a track that arrives with the screen open goes at the end. `order` is
 *  extended with the new ones, which are returned. */
export function arrivals(order: string[], keys: string[]): string[] {
  const known = new Set(order)
  const fresh = keys.filter((k) => !known.has(k))
  order.push(...fresh)
  return fresh
}

/** Only a track the writer would change can be marked. */
export const isWritable = (x: Pick<WriteTrack, 'status'>): boolean => x.status === 'WOULD_WRITE'

/** A track with nothing left to write behaves like any other; any other ready track left unmarked stays as it is in the
 *  playlists. */
export function frozenIds(tracks: WriteTrack[], marked: ReadonlySet<string>): string[] {
  return tracks.filter((x) => !marked.has(x.key) && x.status !== 'NOOP_ALREADY_CURRENT').map((x) => x.contentId)
}

/** The first write of the new music comes with ONE track marked (preferably one with cues of the person's own):
 *  "first" = nothing from the new-music folder has been written yet. Otherwise every writable track comes marked. */
export function initialMarked(tracks: WriteTrack[], nothingNewWritten: boolean, fromNewMusic: (key: string) => boolean,
  ownCues: (key: string) => number): Set<string> {
  const writable = tracks.filter(isWritable)
  const fresh = writable.filter((x) => fromNewMusic(x.key))
  const firstTime = nothingNewWritten && fresh.length > 0 && fresh.every((x) => x.kind === 'new')
  if (!firstTime || writable.length < 2) return new Set(writable.map((x) => x.key))
  return new Set([(fresh.find((x) => ownCues(x.key) > 0) ?? fresh[0]!).key])
}

export interface PlaylistLine { enters: LoopKey[]; leaves: LoopKey[]; stays: LoopKey[] }

type Item = LoopWriteReport['playlists'][number]
const touched = (p: Item): boolean => p.status === 'create' || p.status === 'update'

/** What happens to one track in the loop playlists (one changed by hand in Rekordbox is left alone). */
export function playlistLine(report: LoopWriteReport, contentId: string): PlaylistLine {
  const out: PlaylistLine = { enters: [], leaves: [], stays: [] }
  for (const p of report.playlists) {
    if (touched(p) && p.addedIds.includes(contentId)) out.enters.push(p.loop)
    else if (touched(p) && p.removedIds.includes(contentId)) out.leaves.push(p.loop)
    else if ((report.lists[String(p.loop)] ?? []).includes(contentId) && (touched(p) || p.status === 'unchanged')) out.stays.push(p.loop)
  }
  return out
}

/** Is there anything for a playlist write to do? (the empty folder alone is not a reason to write) */
export function playlistsDue(report: LoopWriteReport | null): boolean {
  return !!report && report.playlists.some((p) => (p.status === 'create' && p.added > 0) || p.status === 'update' || p.renamedFrom !== null)
}

/** Rows for the tracks that only move in or out of a playlist. */
export function onlyPlaylistRows(report: LoopWriteReport | null, listed: ReadonlySet<string>): Array<{ contentId: string; name: string; durationMs: number; strip: Array<{ ms: number; color: string | null }> }> {
  if (!report || !playlistsDue(report)) return []
  const moved = new Set(report.playlists.filter(touched).flatMap((p) => [...p.addedIds, ...p.removedIds]))
  return Object.entries(report.others).filter(([id]) => moved.has(id) && !listed.has(id)).map(([contentId, o]) => ({ contentId, ...o }))
}

export interface Line { what: string; how: string }

/** The lines under the two strips: only what changes, with times. */
export function changeLines(x: WriteTrack, ownCues: number): Line[] {
  const lines: Line[] = []
  if (x.kind === 'new') {
    lines.push({ what: t.seAgrega, how: t.cuesYSecciones(x.cueCount, x.sectionCount) }, { what: t.hoyEnRekordbox, how: t.nadaDePha })
  } else {
    const comments: string[] = []
    for (const c of x.changes) {
      if (c.kind === 'moved') lines.push({ what: t.seMueveUnCue, how: `${clockOf(c.ms)} → ${clockOf(c.toMs ?? c.ms)}` })
      else if (c.kind === 'colour') lines.push({ what: t.cambiaDeColor, how: t.deColorAColor(clockOf(c.ms), colourWord(c.from), colourWord(c.to)) })
      else if (c.kind === 'added') lines.push({ what: t.seAgregaUnCue, how: clockOf(c.ms) })
      else if (c.kind === 'removed') lines.push({ what: t.seQuitaUnCue, how: clockOf(c.ms) })
      else comments.push(`${clockOf(c.ms)} ${c.from || t.comentarioVacio} → ${c.to || t.comentarioVacio}`)
    }
    if (comments.length) lines.push({ what: t.comentarios, how: comments.join(' · ') })
    for (const c of x.sectionChanges) {
      if (c.kind === 'moved') lines.push({ what: t.seMueveEl(c.section), how: `${clockOf(c.ms)} → ${clockOf(c.toMs ?? c.ms)}` })
      else if (c.kind === 'added') lines.push({ what: t.seAgregaEl(c.section), how: clockOf(c.ms) })
      else if (c.kind === 'removed') lines.push({ what: t.seQuitaEl(c.section), how: clockOf(c.ms) })
      else lines.push({ what: t.cambiaColorDel(c.section), how: clockOf(c.ms) })
    }
    if (lines.length === 0) lines.push({ what: t.nadaCambia, how: '' })
  }
  if (ownCues > 0) lines.push({ what: t.tusCues, how: t.seConservan(ownCues) })
  return lines
}

export interface SlidingSegment extends Segment { from: { left: number; width: number; colour: string | null } }

/** The «Va a quedar» strip with where each piece was before, so a cue that moves or is repainted slides to its place. */
export function slidingSegments(x: WriteTrack): SlidingSegment[] {
  const moved = new Map(x.changes.filter((c) => c.kind === 'moved').map((c) => [c.toMs!, c.ms]))
  const added = new Set(x.changes.filter((c) => c.kind === 'added').map((c) => c.ms))
  const before = new Map(x.today.strip.map((c) => [c.ms, c.color]))
  const starts = x.after.strip.map((c) => moved.get(c.ms) ?? c.ms)
  const now = segments(x.after.strip, x.durationMs)
  const was = segments(x.after.strip.map((c, i) => ({ ms: starts[i]!, color: before.get(starts[i]!) ?? c.color })), x.durationMs)
  return now.map((s, i) => ({ ...s, from: added.has(x.after.strip[i]!.ms) ? { left: s.left, width: 0, colour: s.colour } : { left: was[i]!.left, width: Math.max(0, was[i]!.width), colour: was[i]!.colour } }))
}

/** «Hoy a las 18:20», «Ayer a las 18:20», «12/12 a las 18:20». */
export function whenWords(iso: string, now: Date): string {
  const d = new Date(iso)
  const hour = d.toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit', hour12: false })
  const days = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() - new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()) / 86_400_000)
  if (days === 0) return t.hoyALas(hour)
  if (days === 1) return t.ayerALas(hour)
  return t.elDiaALas(d.toLocaleDateString('es-AR', { day: 'numeric', month: 'numeric' }), hour)
}
