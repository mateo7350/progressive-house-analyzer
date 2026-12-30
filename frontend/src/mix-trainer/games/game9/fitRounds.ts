// «Encastrar fragmentos»: the mixes of one game. Five, or all there are when fewer: each one two different tracks whose
// BPM differ 6 % at most (the CDJ's range) with one of the three energies, its best mix worth 75 points or more, no
// combination twice, and the three energies at least once when the tracks allow it.
import { armaRonda, type Energia, type Ronda } from './encastre'
import type { FitTrack } from './fitLibrary'

export const MIXES = 5
export const MIN_BEST = 75
export const ENERGIES: readonly Energia[] = ['bajar', 'mantener', 'subir']

export interface FitRound { a: FitTrack; b: FitTrack; ronda: Ronda }
export interface Candidate<T> { a: T; b: T; que: Energia }

export function candidates<T extends { bpm: number }>(tracks: T[]): Candidate<T>[] {
  return tracks.flatMap((a) => tracks
    .filter((b) => b !== a && Math.abs(a.bpm / b.bpm - 1) <= 0.06)
    .flatMap((b) => ENERGIES.map((que) => ({ a, b, que }))))
}

function shuffled<T>(items: readonly T[], random: () => number): T[] {
  const out = [...items]
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1))
    ;[out[i], out[j]] = [out[j]!, out[i]!]
  }
  return out
}

/** `pause` lets the screen breathe between two searches (each may take about a tenth of a second). */
export async function buildRounds(tracks: FitTrack[], random: () => number = Math.random, pause: () => Promise<void> = () => new Promise((done) => setTimeout(done))): Promise<FitRound[]> {
  const left = shuffled(candidates(tracks), random)
  const out: FitRound[] = []
  const take = async (wanted: (que: Energia) => boolean): Promise<boolean> => {
    for (let i = 0; i < left.length; i++) {
      const { a, b, que } = left[i]!
      if (!wanted(que)) continue
      await pause()
      const ronda = armaRonda(a.game, b.game, que)
      left.splice(i--, 1)
      if (ronda && ronda.top.e.total >= MIN_BEST) {
        out.push({ a, b, ronda })
        return true
      }
    }
    return false
  }
  for (const energy of ENERGIES) await take((que) => que === energy)
  while (out.length < MIXES && await take(() => true)) { /* one more */ }
  return shuffled(out, random)
}
