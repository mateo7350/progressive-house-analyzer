// Pure waveform peak computation for "Para revisar"'s real waveform (redesign point 0 follow-up). No fs, no
// child_process, no fetch - takes decoded PCM samples and buckets them into [min, max] pairs, so it is testable
// with plain node the same way as every other *Logic.ts/*Guards.ts file in this project. The IO side (ffmpeg
// decode, disk cache) lives in waveformCache.ts.

/** How many [min, max] buckets per second of audio the cache stores - fine enough to look like a real waveform
 * once resampled onto a few thousand pixels client-side, coarse enough to keep a whole-track cache file small. */
export const PEAKS_PER_SECOND = 20

/**
 * Buckets 16-bit PCM mono ``samples`` (each -32768..32767) into one [min, max] pair (each -1..1) per
 * ``sampleRate / peaksPerSecond`` samples. The last bucket is kept even if shorter than the others (a track's
 * length is rarely an exact multiple of the bucket size). Empty input gives an empty array.
 */
export function computeWaveformPeaks(samples: ArrayLike<number>, sampleRate: number, peaksPerSecond: number = PEAKS_PER_SECOND): Array<[number, number]> {
  if (samples.length === 0 || sampleRate <= 0 || peaksPerSecond <= 0) return []
  const bucketSize = Math.max(1, Math.round(sampleRate / peaksPerSecond))
  const peaks: Array<[number, number]> = []
  for (let start = 0; start < samples.length; start += bucketSize) {
    const end = Math.min(samples.length, start + bucketSize)
    let min = 1
    let max = -1
    for (let i = start; i < end; i++) {
      const v = (samples[i] ?? 0) / 32768
      if (v < min) min = v
      if (v > max) max = v
    }
    peaks.push([Number(min.toFixed(4)), Number(max.toFixed(4))])
  }
  return peaks
}

/** Converts a raw little-endian 16-bit PCM Buffer/Uint8Array into the Int16Array computeWaveformPeaks expects. */
export function pcm16LEToSamples(buf: Uint8Array): Int16Array {
  // Buffer.byteOffset/byteLength matter when buf is a Node Buffer view over a larger pool - slice to be exact.
  const evenLength = buf.length - (buf.length % 2)
  return new Int16Array(buf.buffer, buf.byteOffset, evenLength / 2)
}
