// What happens to a downloaded file right after it is safely on disk, in this
// order:
//   1. Artist/Title are written into the WAV (wavMetadata.ts)   - tagDownloadedFile
//   2. the file is appended to the active Download Playlist      - recordDownload
// Neither step can fail the download: problems are returned in the result
// (and logged), the audio file is never deleted or altered by a failure.
//
// Artist/Title are ONLY the values PHA got from Bandcamp for that download
// (Subsonic's song metadata for official downloads, the Discover result for
// manual imports). Nothing is ever inferred from the file name, and empty
// values are simply not written.
import { writeWavInfoTags, type WavTags, type WavTagResult } from './wavMetadata'
import { recordDownload, type RecordResult } from './downloadPlaylists'

/** A tag value from request data: a trimmed string, or '' for anything else. */
export function cleanTag(value: unknown): string {
  const s = typeof value === 'string' ? value.trim() : ''
  // exactly what JavaScript makes of a missing value (String(undefined), String(null)): never a tag. Found 2026-12-09: a WAV carried
  // the artist tag "undefined", Rekordbox read it at import and created an artist with that name.
  return s === 'undefined' || s === 'null' ? '' : s
}

/** Some Bandcamp releases store a track's own title as "<artist> - <real title>" (the artist typed it that way
 * when uploading). Used verbatim, that duplicates the artist into both the filename and the WAV title tag
 * ("Artist - Artist - Title.wav", INAM "Artist - Title"). Strips exactly one leading "<artist> - " (case-
 * insensitive), and ONLY that - a " - " elsewhere in the title (e.g. "Title - Dub Mix") is never touched, since
 * it doesn't match the artist at the start. Empty artist or title is returned unchanged. */
export type RatingColorValidation =
  | { ok: true; rating: number }
  | { ok: false; error: 'rating_required' | 'color_required'; message: string }

/** 2026-10-07 (Discover "Fase 1" point 1): rating (0-5) and color are mandatory for every Discover import. The
 * client already disables "Import Downloaded File" until both are chosen - this validates the same rule
 * server-side, defense in depth, never the only check. `ratingRaw`/`colorRaw` are the decoded X-PHA-Rating /
 * X-PHA-Color header values (empty string = not chosen). */
export function validateRatingAndColor(ratingRaw: string, colorRaw: string): RatingColorValidation {
  const rating = ratingRaw === '' ? NaN : Number(ratingRaw)
  if (!Number.isInteger(rating) || rating < 0 || rating > 5) {
    return { ok: false, error: 'rating_required', message: 'Elegí un rating (0 a 5 estrellas) antes de importar.' }
  }
  if (!colorRaw) {
    return { ok: false, error: 'color_required', message: 'Elegí un color antes de importar.' }
  }
  return { ok: true, rating }
}

export function stripArtistPrefix(title: string, artist: string): string {
  const a = artist.trim()
  const t = title.trim()
  if (!a || !t) return t
  const prefix = `${a} - `
  if (t.slice(0, prefix.length).toLowerCase() === prefix.toLowerCase()) return t.slice(prefix.length).trim()
  return t
}

/** Writes Artist/Title into the file if it is a WAV. Never throws. Non-WAV
 * files come back as { status: 'skipped', reason: 'not_wav' } untouched. */
export function tagDownloadedFile(audioPath: string, tags: WavTags): WavTagResult {
  let result: WavTagResult
  try {
    result = writeWavInfoTags(audioPath, tags)
  } catch (err) {
    result = { status: 'error', error: err instanceof Error ? err.message : String(err) }
  }
  if (result.status === 'error') console.warn(`[wav-metadata] could not write Artist/Title into ${audioPath}: ${result.error}`)
  return result
}

export interface FinalizeResult {
  metadata: WavTagResult
  playlist: RecordResult
}

/** Metadata first, then the active playlist - the playlist step runs whatever
 * the metadata step reported. */
export function finalizeDownload(configDir: string, audioPath: string, tags: WavTags, playlistLabel?: string): FinalizeResult {
  const metadata = tagDownloadedFile(audioPath, tags)
  const playlist = recordDownload(configDir, audioPath, playlistLabel)
  return { metadata, playlist }
}
