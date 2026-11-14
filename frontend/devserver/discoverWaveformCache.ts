// Disk cache for Discover preview-waveform envelopes (2026-10-15 "mini waveform on Discover cards" feature;
// 2026-10-15 re-tuned to RMS + per-track scaling after a real-data diagnosis - see below). Separate from
// waveformCache.ts (that one is keyed by a local file's path+mtime, for library tracks already on disk; this one is
// keyed by a Bandcamp release URL + track number, for a track that may never be imported at all).
//
// WHY RMS instead of waveformPeaks.ts's computeWaveformPeaks (deliberately NOT reused here): a real diagnosis
// (comparing this preview against real Rekordbox PWV6/PWV7 data for the same track) found computeWaveformPeaks's
// per-bucket true-SAMPLE-peak metric looks much flatter than Rekordbox's own waveform on loud, limited masters -
// the sample peak sits near the ceiling almost everywhere except a real breakdown, since mastering limiters push
// peaks to the ceiling regardless of how dense/energetic a section actually is. Measured on a real track: peak's
// coefficient of variation was 0.292 vs RMS's 0.484 at the same bucket rate - RMS tracks perceived energy/density,
// which is what actually varies between a build-up, a breakdown and a drop. computeWaveformPeaks itself is NOT
// touched: it is still exactly what Review/Mix Trainer's real-file waveform (waveformCache.ts) uses, and that path
// is validated and out of scope here. rmsEnvelope/normalizeToOwnRange below are new, separate functions that exist
// only for this Discover preview.
//
// WHY per-track (p90) scaling instead of a fixed 0..1 range: the same diagnosis found most of a loud track's RMS
// values clustered well below any fixed ceiling (a heavily-limited master's RMS rarely approaches 1.0 even in its
// loudest moments), so a fixed-scale render still looked flat. Normalizing each track's own envelope by its own
// 90th percentile stretches that track's REAL variation (build/breakdown/drop) to fill the available height,
// whatever its overall mastering loudness - cheap, deterministic, computed once and cached with the result.
//
// WHY a separate cache dir/key scheme instead of reusing waveformFor(): that function's cache key is (path, mtime) -
// there is no local file here, and the key must stay stable across requests even though the underlying signed
// bcbits.com stream URL changes every time it's re-resolved (same reasoning as buildStreamPath never exposing the
// signed URL to the browser - see discoverStream.ts). The key here is the stable (releaseUrl, trackNum) pair.
//
// Nothing here ever writes the decoded/downloaded audio to disk: decodePcmFromUrl pipes ffmpeg's OWN fetch of the
// URL straight to stdout in memory, and only the small computed envelope JSON ever touches the cache directory.
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, unlinkSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { spawn } from 'node:child_process'
import { pcm16LEToSamples } from './waveformPeaks'

/** Lower than the library-track waveform cache (20/s): this is a quick-glance sparkline in a small card, not a
 * scrubbable "Para revisar" timeline, so a coarser envelope keeps cache files and decode time smaller. */
export const PREVIEW_PEAKS_PER_SECOND = 5
export const PREVIEW_SAMPLE_RATE = 8000
/** Which percentile of this track's OWN RMS values maps to "full height" - not the single max (one loud hit
 * shouldn't flatten everything else), not the median (would clip too much of the track) - the 90th percentile is
 * close to "typical loud section" while still letting the loudest ~10% (drops, accents) read as visibly taller. */
export const SCALE_PERCENTILE = 90

/** Per-bucket RMS (root-mean-square) of ``samples`` - energy/perceived-loudness over time, not the single loudest
 * sample in each window (that is computeWaveformPeaks's job, used elsewhere for real Rekordbox data - never here).
 * ``samples`` are raw 16-bit PCM values (-32768..32767), normalized to -1..1 before squaring. */
export function rmsEnvelope(samples: ArrayLike<number>, sampleRate: number, perSecond: number): number[] {
  if (samples.length === 0 || sampleRate <= 0 || perSecond <= 0) return []
  const bucket = Math.max(1, Math.round(sampleRate / perSecond))
  const n = Math.floor(samples.length / bucket)
  const out = new Array<number>(n)
  for (let i = 0; i < n; i++) {
    let sumSq = 0
    const start = i * bucket
    const end = start + bucket
    for (let j = start; j < end; j++) {
      const v = (samples[j] ?? 0) / 32768
      sumSq += v * v
    }
    out[i] = Math.sqrt(sumSq / bucket)
  }
  return out
}

/** Rescales ``values`` so its own ``percentile``-th value maps to 1.0 - this track's real dynamic range fills the
 * available height, whatever its overall mastering loudness. Values above that percentile can exceed 1 (a real
 * accent/drop reads as "louder than typical", not clipped away); the renderer clamps for drawing. Returns all
 * zeros, never NaN/Infinity, for silence or a single-bucket track. */
export function normalizeToOwnRange(values: number[], percentile: number = SCALE_PERCENTILE): number[] {
  if (values.length === 0) return values
  const sorted = [...values].sort((a, b) => a - b)
  const idx = Math.min(sorted.length - 1, Math.floor((percentile / 100) * sorted.length))
  const ref = sorted[idx] ?? 0
  if (ref <= 1e-6) return values.map(() => 0)
  return values.map((v) => v / ref)
}

/** Oldest-entry eviction once the cache directory holds this many tracks - same bounded-cache shape as
 * rekordboxReviewPlugin.ts's in-memory fullTrackCache, just on disk here (entries are a few KB of JSON each, not
 * audio, so this comfortably covers months of exploratory Discover browsing before anything is evicted). */
export const MAX_CACHE_ENTRIES = 300

export interface PreviewWaveformResult {
  peaksPerSecond: number
  durationMs: number
  /** RMS per bucket, already scaled to THIS track's own SCALE_PERCENTILE (see header comment) - typically 0..~1.3,
   * never a raw [min,max] sample-peak pair. */
  envelope: number[]
}

export type DecodePcmFromUrl = (url: string) => Promise<Buffer>

function cacheKeyFor(releaseUrl: string, trackNum: number | undefined): string {
  return createHash('sha1').update(`${releaseUrl}|${trackNum ?? ''}|${PREVIEW_PEAKS_PER_SECOND}|${PREVIEW_SAMPLE_RATE}`).digest('hex')
}

/** Evicts the oldest cache file(s) (by mtime) once the directory holds more than MAX_CACHE_ENTRIES - called after
 * every fresh write, never on a cache hit (a hit never changes the directory's contents or ages). */
function evictOldestIfOverCap(cacheDir: string) {
  let names: string[]
  try {
    names = readdirSync(cacheDir).filter((n) => n.endsWith('.json'))
  } catch {
    return
  }
  if (names.length <= MAX_CACHE_ENTRIES) return
  const withAge = names.map((n) => {
    const p = join(cacheDir, n)
    try {
      return { p, mtimeMs: statSync(p).mtimeMs }
    } catch {
      return { p, mtimeMs: 0 }
    }
  })
  withAge.sort((a, b) => a.mtimeMs - b.mtimeMs)
  for (const { p } of withAge.slice(0, withAge.length - MAX_CACHE_ENTRIES)) {
    try {
      unlinkSync(p)
    } catch {
      // best-effort: a concurrent request may have already evicted/replaced this same file
    }
  }
}

/**
 * Cached preview-waveform peaks for one Bandcamp track, keyed by (releaseUrl, trackNum) - NEVER by the signed
 * stream URL, which changes on every resolution. A cache hit never calls ``resolveUrl``/``decode`` again (the
 * track's own public stream is assumed stable content once published - unlike a local library file, there is no
 * mtime to detect a changed master here). ``resolveUrl`` is called lazily, only on a miss, so a cache hit costs
 * nothing beyond one disk read. Returns null when there's no public stream to preview at all (purchase-only /
 * unresolvable release) - never a fabricated empty waveform.
 */
export async function waveformForRelease(
  cacheDir: string,
  releaseUrl: string,
  trackNum: number | undefined,
  resolveUrl: () => Promise<string | null>,
  decode: DecodePcmFromUrl,
): Promise<PreviewWaveformResult | null> {
  const file = join(cacheDir, `${cacheKeyFor(releaseUrl, trackNum)}.json`)
  if (existsSync(file)) {
    try {
      return JSON.parse(readFileSync(file, 'utf-8')) as PreviewWaveformResult
    } catch {
      // corrupt/partial cache file - fall through and recompute
    }
  }
  const streamUrl = await resolveUrl()
  if (!streamUrl) return null
  const pcm = await decode(streamUrl)
  const samples = pcm16LEToSamples(pcm)
  const raw = rmsEnvelope(samples, PREVIEW_SAMPLE_RATE, PREVIEW_PEAKS_PER_SECOND)
  const envelope = normalizeToOwnRange(raw, SCALE_PERCENTILE)
  const durationMs = Math.round((samples.length / PREVIEW_SAMPLE_RATE) * 1000)
  const result: PreviewWaveformResult = { peaksPerSecond: PREVIEW_PEAKS_PER_SECOND, durationMs, envelope }
  mkdirSync(cacheDir, { recursive: true })
  writeFileSync(file, JSON.stringify(result))
  evictOldestIfOverCap(cacheDir)
  return result
}

/** Decodes the audio at ``url`` (a Bandcamp mp3-128 stream) to raw mono 16-bit PCM via ffmpeg - ffmpeg itself does
 * the HTTP fetch (nothing is buffered/written to disk by this process in between; the bytes only ever exist as
 * ffmpeg's own stdout stream in memory). Mirrors rekordboxReviewPlugin.ts's decodePcm, but for a URL source and
 * with the project's own User-Agent (same one every other Bandcamp request in this codebase uses) so ffmpeg's
 * request looks like the same kind of fetch, not a default-libavformat one. */
export function decodePcmFromUrl(ffmpeg: string, url: string, userAgent: string): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const args = ['-v', 'error', '-user_agent', userAgent, '-i', url, '-ac', '1', '-ar', String(PREVIEW_SAMPLE_RATE), '-f', 's16le', '-']
    const child = spawn(ffmpeg, args, { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true })
    const chunks: Buffer[] = []
    child.stdout.on('data', (d) => chunks.push(d))
    let stderr = ''
    child.stderr.on('data', (d) => (stderr += String(d)))
    child.on('error', reject)
    child.on('close', (code) => {
      if (code !== 0) reject(new Error(stderr.slice(0, 300) || `ffmpeg exited with code ${code}`))
      else resolve(Buffer.concat(chunks))
    })
  })
}
