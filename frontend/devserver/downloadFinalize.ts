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
  return typeof value === 'string' ? value.trim() : ''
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
