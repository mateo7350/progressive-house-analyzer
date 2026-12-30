// «Encastrar fragmentos»: mate's tracks as the game's logic (encastre.js) takes them. Read-only: the section marks, the
// plan's memory cues, its beat grid and Rekordbox's waveform; nothing is analysed, imported or exported for the game.
// A track enters when it has its five sections marked, memory cues and Rekordbox's 3-band waveform, and it is read again
// each time the game is opened. Everything is counted in half quadratures (16 beats) from the grid's first one.
import type { z } from 'zod'
import { apiGet } from '../../../api/client'
import { colors } from '../../../app/theme'
import { FitTracksSchema } from '../../../api/phaSchemas'
import type { RealTrackWaveform } from '../../../data/realWaveformData'
import { OVERVIEW_3BAND_GAIN, REKORDBOX_VISUAL_APPROXIMATION_WEIGHTS } from '../../../dj-ui/rekordboxVisualApproximation'
import { reviewApi } from '../../../prepare/reviewApi'
import { toThreeBandWaveform } from '../../../prepare/reviewLogic'
import { toRealTrackWaveform } from '../../../prepare/reviewWaveformAdapter'
import { T } from '../../../texts'
import { COLORS } from '../../shared/colorSystem'
import { bandasDe, piezas, track, type Color, type Pieza, type TrackJuego } from './encastre'

interface FitCue { time: number; name: string }

export interface FitTrack {
  id: string
  name: string
  artist: string
  bpm: number
  key: string
  real: RealTrackWaveform
  /** Seconds of every beat. */
  beats: number[]
  /** Seconds of every half-quadrature position. */
  half: number[]
  cues: FitCue[]
  game: TrackJuego
  pieces: Pieza[]
}

/** The colour of a memory cue (Rekordbox's label) as the game's logic names it. */
const GAME_COLOR: Record<string, Color> = { RED: 'rojo', ORANGE: 'naranja', YELLOW: 'amarillo', AQUAMARINE: 'celeste', BLUE: 'azul', PURPLE: 'violeta', GREEN: 'neutro', PINK: 'voz' }

/** The colour that cue is drawn with everywhere in PHA. */
export const toneHex = (color: Color | null | undefined): string => COLORS.find((c) => GAME_COLOR[c.name] === color)?.hex ?? colors.textFaint

/** The colour of each half quadrature: the one of the cue that covers most of it. Unknown stays null. */
export function halfColors(cues: FitCue[], half: number[]): (Color | null)[] {
  const sorted = [...cues].sort((a, b) => a.time - b.time)
  return half.slice(0, -1).map((from, h) => {
    const to = half[h + 1]!
    const share = new Map<Color, number>()
    sorted.forEach((cue, i) => {
      const covered = Math.min(to, sorted[i + 1]?.time ?? Infinity) - Math.max(from, cue.time)
      const color = GAME_COLOR[cue.name]
      if (covered > 0 && color) share.set(color, (share.get(color) ?? 0) + covered)
    })
    return [...share].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null
  })
}

/** Where the five sections start, in half quadratures (the Intro at 0). null when a mark is more than 4 beats from every
 *  half quadrature, or two sections would start on the same one: that track does not enter. */
export function sectionStarts(marks: number[], half: number[], bpm: number): number[] | null {
  const limit = (4 * 60) / bpm + 0.01
  const out = [0]
  for (const seconds of marks) {
    let best = 0
    half.forEach((at, i) => { if (Math.abs(at - seconds) < Math.abs(half[best]! - seconds)) best = i })
    if (Math.abs(half[best]! - seconds) > limit || best <= out[out.length - 1]! || best >= half.length - 1) return null
    out.push(best)
  }
  return out
}

/** The half-quadrature grid: every 16th beat, in whole quadratures. */
export function halfGrid(beats: number[]): number[] {
  const last = Math.min(Math.floor(beats.length / 32) * 2, Math.floor((beats.length - 1) / 16))
  return Array.from({ length: last + 1 }, (_, h) => beats[h * 16]!)
}

type Listed = z.infer<typeof FitTracksSchema>['tracks'][number]

/** null when it cannot be played: Rekordbox has no 3-band waveform for it yet, or a section is off the grid. */
async function loadOne(listed: Listed): Promise<FitTrack | null> {
  const { contentId, title, bpm, key, beats } = listed
  const artist = listed.artist || T.mixTrainer.gameData.artistaDesconocido
  const half = halfGrid(beats)
  const starts = half.length < 3 ? null : sectionStarts(listed.marks, half, bpm)
  if (!starts) return null
  const read = await reviewApi.waveform3Band(contentId)
  const bandsRead = read.ok ? toThreeBandWaveform(read.data) : null
  if (!bandsRead?.available || !bandsRead.durationSeconds) return null
  const drawn = toRealTrackWaveform(contentId, title, bandsRead)
  const real: RealTrackWaveform = { ...drawn, meta: { ...drawn.meta, artist, bpm, key } }
  const cues = listed.cues.map((c) => ({ time: c.start_seconds, name: c.color })).sort((a, b) => a.time - b.time)
  const bands = bandasDe(real.threeBandPreview, half.map((at) => at / real.meta.durationSeconds), REKORDBOX_VISUAL_APPROXIMATION_WEIGHTS, OVERVIEW_3BAND_GAIN)
  const game = track(starts, halfColors(cues, half), bands)
  return { id: contentId, name: title, artist, bpm, key, real, beats, half, cues, game, pieces: piezas(game) }
}

export async function loadFitTracks(): Promise<FitTrack[]> {
  const { tracks } = await apiGet('/api/training/tracks', FitTracksSchema)
  const loaded = await Promise.all(tracks.map(loadOne))
  return loaded.filter((t): t is FitTrack => t !== null)
}
