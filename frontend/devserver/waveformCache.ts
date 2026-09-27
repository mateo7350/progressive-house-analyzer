// Disk cache for real waveform peaks (redesign point 0 follow-up), keyed by (audio file path, its mtime). The
// actual decode (ffmpeg -> raw PCM) is injected as ``decodePcm`` so this module's caching/bucketing behaviour is
// testable without spawning ffmpeg or touching a real audio file - see rekordboxReviewPlugin.ts for the real
// ffmpeg-backed decoder used at runtime.
//
// This is the MONO envelope only (a single [min, max] pair per bucket) - it feeds RealTrackWaveform's
// blueDetail/overviewPreview fields (mode='blue'), which "Para revisar" no longer renders (it uses mode='threeBand'
// with REAL Rekordbox ANLZ data instead - see reviewWaveformAdapter.ts and the /waveform-3band route). Those
// fields are kept valid/unused rather than removed, so this module stays too; nothing here fabricates a 3-band
// split from this mono data (an earlier attempt at that - 3 extra ffmpeg band-pass decodes - was reverted: the
// resulting low/mid/high were an invented approximation, not real Rekordbox data, and looked visibly wrong next
// to Mix Trainer's real PWV6/PWV7 rendering).
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { PEAKS_PER_SECOND, computeWaveformPeaks, pcm16LEToSamples } from './waveformPeaks'

/** Sample rate the audio is decoded to before bucketing - only the envelope matters here, not audio quality, so
 * this stays low to keep decode time and the raw PCM buffer small. */
export const WAVEFORM_SAMPLE_RATE = 8000

export interface WaveformResult {
  peaksPerSecond: number
  durationMs: number
  peaks: Array<[number, number]>
}

export type DecodePcm = (path: string) => Promise<Buffer>

function cacheFileFor(cacheDir: string, path: string, mtimeMs: number): string {
  const hash = createHash('sha1').update(`${path}|${mtimeMs}|${PEAKS_PER_SECOND}|${WAVEFORM_SAMPLE_RATE}`).digest('hex')
  return join(cacheDir, `${hash}.json`)
}

/**
 * Cached waveform peaks for the audio file at ``path``. A cache hit (same path + same mtime, i.e. the file has
 * not changed since it was last decoded) never calls ``decodePcm`` again. On a miss (or a corrupt cache file),
 * decodes, buckets, writes the cache file, and returns the fresh result.
 */
export async function waveformFor(cacheDir: string, path: string, decodePcm: DecodePcm): Promise<WaveformResult> {
  const mtimeMs = statSync(path).mtimeMs
  const file = cacheFileFor(cacheDir, path, mtimeMs)
  if (existsSync(file)) {
    try {
      return JSON.parse(readFileSync(file, 'utf-8')) as WaveformResult
    } catch {
      // corrupt/partial cache file - fall through and recompute
    }
  }
  const pcm = await decodePcm(path)
  const samples = pcm16LEToSamples(pcm)
  const peaks = computeWaveformPeaks(samples, WAVEFORM_SAMPLE_RATE, PEAKS_PER_SECOND)
  const durationMs = Math.round((samples.length / WAVEFORM_SAMPLE_RATE) * 1000)
  const result: WaveformResult = { peaksPerSecond: PEAKS_PER_SECOND, durationMs, peaks }
  mkdirSync(cacheDir, { recursive: true })
  writeFileSync(file, JSON.stringify(result))
  return result
}
