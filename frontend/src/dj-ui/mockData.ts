// Mock data/state for the CDJ screen visual POC only.
// No real audio, no real analysis output is used here — this is purely
// synthetic data/state so the two decks have something plausible to show
// and to drive (mock clock only, no audio engine).

import { createMockWaveformSource, type WaveformSource } from './waveformSource'
import type { WaveformMode } from './CDJWaveform'
import { REAL_DATA_TRACK_IDS, type RealTrackWaveform } from '../data/realWaveformData'

export interface PhraseSegment {
  startSeconds: number
  endSeconds: number
  color: string
  label: string
}

export interface TrackDef {
  id: string
  name: string
  bpm: number
  key: string
  duration: number
  hasRealData: boolean
}

export const TRACKS: TrackDef[] = [
  { id: 'running_in_circles', name: 'Running In Circles (Dion Paola Aus Remix)', bpm: 124.0, key: '8A', duration: 360, hasRealData: true },
  { id: 'escape_velocity', name: 'Escape Velocity (Ezequiel Arias Remix)', bpm: 126.0, key: '9A', duration: 340, hasRealData: true },
  { id: 'closure', name: 'Closure (Extended Mix)', bpm: 122.0, key: '5A', duration: 380, hasRealData: false },
  { id: 'coaster', name: 'Coaster (Durante Remix)', bpm: 128.0, key: '11A', duration: 350, hasRealData: false },
].map((t) => ({ ...t, hasRealData: REAL_DATA_TRACK_IDS.has(t.id) }))

export function makeBeatTimes(durationSeconds: number, bpm: number): number[] {
  const period = 60 / bpm
  const beats: number[] = []
  for (let t = 0; t < durationSeconds; t += period) beats.push(t)
  return beats
}

const PHRASE_PALETTE = ['#3fb6ff', '#8bd450', '#ffd166', '#ff8a5c', '#c792ea', '#5ee6c4']

export function makePhraseSegments(durationSeconds: number, bpm: number): PhraseSegment[] {
  const phraseSeconds = (60 / bpm) * 32 // 32-beat quadrature, matches phrase_analysis.py convention
  const segments: PhraseSegment[] = []
  let t = 0
  let index = 0
  while (t < durationSeconds) {
    const end = Math.min(durationSeconds, t + phraseSeconds)
    segments.push({ startSeconds: t, endSeconds: end, color: PHRASE_PALETTE[index % PHRASE_PALETTE.length] ?? '', label: '' })
    t = end
    index += 1
  }
  return segments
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

const SKIN_BY_LABEL: Record<string, WaveformMode> = { BLUE: 'blue', RGB: 'rgb', '3BAND': 'threeBand' }
export const SKIN_LABELS = ['BLUE', 'RGB', '3BAND'] as const

export function skinModeFromLabel(label: string): WaveformMode {
  return SKIN_BY_LABEL[label] ?? 'threeBand'
}

export function makeDeckState(trackIndex: number, skin: WaveformMode, seedOffset: number): DeckState {
  const t = TRACKS[trackIndex]
  if (!t) throw new Error(`mockData: no mock track at index ${trackIndex}`)
  return {
    trackIndex,
    trackName: t.name,
    artist: '',
    bpm: t.bpm,
    key: t.key,
    durationSeconds: t.duration,
    currentTime: 0,
    playing: false,
    skin,
    waveform: createMockWaveformSource(trackIndex * 97 + 13 + seedOffset, t.duration, t.bpm),
    beatTimes: makeBeatTimes(t.duration, t.bpm),
    phraseSegments: makePhraseSegments(t.duration, t.bpm),
    real: null,
  }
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
