// Mock data/state for the CDJ screen visual POC only.
// No real audio, no real analysis output is used here — this is purely
// synthetic data/state so the two decks have something plausible to show
// and to drive (mock clock only, no audio engine).

import { type WaveformSource } from './waveformSource'
import type { WaveformMode } from './CDJWaveform'
import { type RealTrackWaveform } from '../data/realWaveformData'

export interface PhraseSegment {
  startSeconds: number
  endSeconds: number
  color: string
  label: string
}

export interface DeckState {
  trackIndex: number
  trackName: string
  artist: string
  bpm: number
  key: string
  durationSeconds: number
  currentTime: number
  playing: boolean
  skin: WaveformMode
  waveform: WaveformSource
  beatTimes: number[]
  phraseSegments: PhraseSegment[]
  /** Real Rekordbox ANLZ data (PWV3/PWV4/PWV5), filled in asynchronously once
   * fetched. null until loaded (or for tracks with no export yet). */
  real: RealTrackWaveform | null
}

export function fmtClock(seconds: number): string {
  const sec = Math.max(0, seconds)
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  const ms = Math.floor((sec - Math.floor(sec)) * 1000)
  return `${m < 10 ? '0' + m : m}:${s < 10 ? '0' + s : s}.${String(ms).padStart(3, '0')}`
}

export function fmtElapsed(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const s = Math.floor(seconds % 60)
  return `${m < 10 ? '0' + m : m}:${s < 10 ? '0' + s : s}`
}
