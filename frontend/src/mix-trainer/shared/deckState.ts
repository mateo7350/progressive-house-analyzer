// The CDJ deck of a Mix Trainer game, built from the track's REAL data only (2026-12-14, real bug: games 1-3 started from
// the mock demo deck and overrode just its labels, so the beat grid and the coloured phrase strip drawn under the real
// waveform were invented). No beat grid exported for a track = no grid drawn, never a made-up one.
import type { RealTrackWaveform } from '../../data/realWaveformData'

export function realDeck(real: RealTrackWaveform, beatTimesSeconds: number[] | null | undefined, currentTimeSeconds: number) {
  const { title, artist, bpm, key, durationSeconds } = real.meta
  return {
    trackIndex: 0,
    trackName: title,
    artist,
    bpm,
    key,
    durationSeconds,
    currentTime: currentTimeSeconds,
    playing: false,
    skin: 'threeBand' as const,
    // never sampled: CDJWaveform/CDJOverview draw `real` whenever it is set - this only satisfies the type
    waveform: { durationSeconds, resolutionPerSecond: 0, sample: () => 0 },
    beatTimes: beatTimesSeconds ?? [],
    phraseSegments: [] as never[], // no invented phrase strip
    real,
  }
}
