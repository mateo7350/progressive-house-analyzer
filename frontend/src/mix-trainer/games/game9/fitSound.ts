// «Encastrar fragmentos»: hearing a mix with the sound of the two real tracks. The server hands over the stretch of each
// one (B already at A's speed, same pitch), and here the pieces of the mix are laid on one clock: both decks start on
// the same sample, loops repeat, B comes in quietly and A lowers before it leaves.
import { align, type Alignment } from './fitAlign'
import type { Arreglo, Tramos } from './encastre'
import type { FitTrack } from './fitLibrary'
import { timeAt } from './fitTime'

export interface Chunk { deck: 0 | 1; at: number; len: number; from: number }

/** What sounds when, in half quadratures: each piece of each track, and the turns of its loop. */
export function chunks(arr: Pick<Arreglo, 'tw' | 'tb' | 'off'>): Chunk[] {
  const out: Chunk[] = []
  const lay = (deck: 0 | 1, pieces: Tramos, shift: number) => {
    for (const p of pieces) {
      const at = shift + p.t
      const head = p.q - p.de
      out.push({ deck, at, len: head, from: p.de })
      for (let j = 0; j < p.x; j += p.l) out.push({ deck, at: at + head + j, len: Math.min(p.l, p.x - j), from: p.q - p.l })
      if (p.a > p.q) out.push({ deck, at: at + head + p.x, len: p.a - p.q, from: p.q })
    }
  }
  lay(0, arr.tw, 0)
  lay(1, arr.tb, arr.off)
  return out.filter((c) => c.len > 0)
}

/** Seconds per half quadrature of a track, from its own grid. */
const spacing = (track: FitTrack): number => (track.half[track.game.fin]! - track.half[0]!) / track.game.fin

export interface Wanted {
  a: FitTrack
  b: FitTrack
  /** The half quadratures of each that the mixes to be heard can reach. */
  fromA: number
  toB: number
}

interface Loaded { buffer: AudioBuffer; from: number; to: number; tempo: number; alignment: Alignment }

export class NoAudio extends Error {
  readonly deck: 'A' | 'B'
  constructor(deck: 'A' | 'B') {
    super('NO_AUDIO')
    this.deck = deck
  }
}

const EDGE = 0.004
const QUIET = 0.3

export class FitPlayer {
  private ctx: AudioContext | null = null
  private loaded: (Loaded | null)[] = [null, null]
  private sources: AudioBufferSourceNode[] = []
  private master: GainNode | null = null
  private started = { clock: 0, h: 0 }
  private per = 1
  private readonly aborted = new AbortController()

  private context(): AudioContext {
    if (!this.ctx) this.ctx = new AudioContext()
    return this.ctx
  }

  private async fetchSide(deck: 'A' | 'B', track: FitTrack, from: number, to: number, tempo: number, places: number[]): Promise<Loaded> {
    const query = new URLSearchParams({ trackId: track.id, from: from.toFixed(3), length: (to - from).toFixed(3), tempo: tempo.toFixed(6) })
    const res = await fetch(`/api/training/segment?${query.toString()}`, { signal: this.aborted.signal })
    if (res.status === 404) throw new NoAudio(deck)
    if (!res.ok) throw new Error(`SEGMENT_${res.status}`)
    const lead = Number(res.headers.get('X-Pha-Lead-Seconds') ?? '0')
    const raw = new Int16Array(await res.arrayBuffer())
    const length = Math.floor(raw.length / 2)
    if (!length) throw new Error('EMPTY_SEGMENT')
    // left while it was arriving: no new audio context for a game that is gone
    this.aborted.signal.throwIfAborted()
    const buffer = this.context().createBuffer(2, length, 44100)
    const left = buffer.getChannelData(0)
    const right = buffer.getChannelData(1)
    const mono = new Float32Array(length)
    for (let i = 0; i < length; i++) {
      left[i] = raw[2 * i]! / 32768
      right[i] = raw[2 * i + 1]! / 32768
      mono[i] = (left[i]! + right[i]!) / 2
    }
    const alignment = align({ sound: mono, rate: 44100, from, tempo }, track.real.threeBandDetail.low, places, -lead)
    return { buffer, from, to, tempo, alignment }
  }

  /** Brings what is missing of both tracks. Already there, nothing is asked again. */
  async load({ a, b, fromA, toB }: Wanted): Promise<void> {
    const tempo = spacing(b) / spacing(a)
    const sides: [track: FitTrack, from: number, to: number, speed: number, places: number[]][] = [
      [a, Math.max(0, a.half[fromA]! - 0.2), a.half[a.game.fin]! + 0.2, 1, [a.game.sec[2]!, a.game.sec[3]!, a.game.sec[4]!]],
      [b, 0, b.half[toB]! + 0.2, tempo, [b.game.sec[1]!, b.game.sec[2]!, Math.round((b.game.sec[2]! + toB) / 2)]],
    ]
    await Promise.all(sides.map(async ([track, from, to, speed, places], i) => {
      const has = this.loaded[i]
      if (has && has.from <= from + 0.01 && has.to >= to - 0.01) return
      this.loaded[i] = await this.fetchSide(i ? 'B' : 'A', track, from, to, speed, places.map((h) => timeAt(track.half, Math.min(h, track.game.fin))))
    }))
    this.per = spacing(a)
  }

  /** How far each track's sound is from Rekordbox's clock across the places measured, in ms; only those over 10 ms. */
  adrift(): { deck: 'A' | 'B'; ms: number }[] {
    return this.loaded.flatMap((side, i) => (side && side.alignment.spread > 0.01 ? [{ deck: (i ? 'B' : 'A') as 'A' | 'B', ms: Math.round(side.alignment.spread * 1000) }] : []))
  }

  /** Plays the mix from the half quadrature `h`. */
  play(arr: Arreglo, a: FitTrack, b: FitTrack, h: number): void {
    const [sideA, sideB] = this.loaded
    if (!sideA || !sideB) return
    this.stop()
    const ctx = this.context()
    void ctx.resume()
    const t0 = ctx.currentTime + 0.08
    this.started = { clock: t0, h }
    const when = (at: number) => t0 + (at - h) * this.per
    const master = ctx.createGain()
    master.gain.value = 0.8
    master.connect(ctx.destination)
    this.master = master

    // the volume of each deck: B enters low and is up in one quadrature, A goes down in the last one before leaving
    const lower = Math.max(arr.off, arr.sale - 2)
    const shapes: [number, number][][] = [[[lower, 1], [arr.sale, 0]], [[arr.off, QUIET], [arr.off + 2, 1]]]
    const decks = shapes.map((points) => {
      const gain = ctx.createGain()
      const [[h0, v0], [h1, v1]] = points as [[number, number], [number, number]]
      const now = h <= h0 ? v0 : h >= h1 ? v1 : v0 + ((v1 - v0) * (h - h0)) / (h1 - h0)
      gain.gain.setValueAtTime(now, t0)
      if (h < h0) gain.gain.setValueAtTime(v0, when(h0))
      if (h < h1) gain.gain.linearRampToValueAtTime(v1, when(h1))
      gain.connect(master)
      return gain
    })

    const sides = [[sideA, a], [sideB, b]] as const
    for (const chunk of chunks(arr)) {
      const end = Math.min(chunk.at + chunk.len, arr.hasta, chunk.deck === 0 ? arr.sale : arr.hasta)
      const begin = Math.max(h, chunk.at)
      // already over, or after that deck is gone
      if (end <= begin) continue
      const [side, track] = sides[chunk.deck]
      const skip = (begin - chunk.at) * this.per
      const at = when(begin)
      const length = (end - begin) * this.per
      const offset = (timeAt(track.half, chunk.from) - side.from) / side.tempo + side.alignment.lag + skip
      const source = ctx.createBufferSource()
      source.buffer = side.buffer
      // a hair of fade at each cut, so it does not click
      const edge = ctx.createGain()
      edge.gain.setValueAtTime(0, at)
      edge.gain.linearRampToValueAtTime(1, at + EDGE)
      edge.gain.setValueAtTime(1, Math.max(at + EDGE, at + length - EDGE))
      edge.gain.linearRampToValueAtTime(0, at + length)
      source.connect(edge)
      edge.connect(decks[chunk.deck]!)
      source.start(at, Math.max(0, offset), length)
      this.sources.push(source)
    }
  }

  /** Where it is playing, in half quadratures. */
  position(): number {
    return this.ctx ? this.started.h + Math.max(0, this.ctx.currentTime - this.started.clock) / this.per : 0
  }

  stop(): void {
    for (const source of this.sources) {
      source.stop()
      source.disconnect()
    }
    this.sources = []
    this.master?.disconnect()
    this.master = null
  }

  /** The game is left or the round changes: nothing keeps sounding or arriving, and the context is closed. */
  close(): void {
    this.aborted.abort()
    this.stop()
    void this.ctx?.close()
    this.ctx = null
    this.loaded = [null, null]
  }
}
