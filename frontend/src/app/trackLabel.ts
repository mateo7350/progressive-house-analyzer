// One place that decides how "Artist — Title" is shown. A missing artist is ALWAYS «Sin artista», never an empty string, never the
// placeholder another tool left behind. Found 2026-12-09: a track showed "undefined — Escape Velocity" because the artist name itself
// was the text "undefined" (written into the file's own tags by an earlier tool and read by Rekordbox).
import { T } from '../texts'

const MISSING_ARTIST = T.app.trackLabel.sinArtista

// what "no artist" looks like when it has been turned into text on its way here (String(undefined), a tool's default, ...)
const PLACEHOLDER_ARTISTS = new Set(['', 'undefined', 'null', 'none', 'nan', T.app.trackLabel.unknownArtist, T.app.trackLabel.artistaDesconocido, 'unknown', 'n/a'])

export function isMissingArtist(artist: unknown): boolean {
  return typeof artist !== 'string' || PLACEHOLDER_ARTISTS.has(artist.trim().toLowerCase())
}

/** The artist as shown to the person. */
export function artistLabel(artist: unknown): string {
  return isMissingArtist(artist) ? MISSING_ARTIST : (artist as string).trim()
}

/** "Artist — Title", with «Sin artista» when the artist is missing. */
export function trackLabel(artist: unknown, title: unknown): string {
  const t = typeof title === 'string' && title.trim() ? title.trim() : T.app.trackLabel.sinTitulo
  return `${artistLabel(artist)} — ${t}`
}

/** Re-labels a stored "Artist — Title" string (the track names PHA keeps in its data files). Text without the separator is left alone. */
export function normalizeTrackName(name: string): string {
  const idx = name.indexOf(' — ')
  const starts = name.startsWith('— ') || name.startsWith(' — ')
  if (idx === -1 && !starts) return name
  if (starts) return `${MISSING_ARTIST} — ${name.replace(/^\s*—\s*/, '')}`
  const artist = name.slice(0, idx)
  return isMissingArtist(artist) ? `${MISSING_ARTIST} — ${name.slice(idx + 3)}` : name
}
