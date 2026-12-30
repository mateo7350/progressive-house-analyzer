// «Encastrar fragmentos»: is the decoded sound where Rekordbox has it? An MP3 comes out of the decoder about 25 ms early
// against Rekordbox's clock, and two tracks playing together would then flam. Rekordbox's own detail waveform is the
// same audio on Rekordbox's clock, so the shift at which the two match is how far off the decoded sound is.

/** Rekordbox's detail waveform has exactly this many points a second. */
export const DETAIL_HZ = 150
const WINDOW = 8
const REACH_MS = 80
const LOW_HZ = 200

/** The energy of the low end, ready to be averaged over any stretch: a running sum of its square. */
function lowSum(sound: Float32Array, rate: number): Float64Array {
  const k = 1 - Math.exp((-2 * Math.PI * LOW_HZ) / rate)
  const low = Float32Array.from(sound)
  // forwards and backwards: nothing is delayed
  let y = low[0] ?? 0
  for (let i = 0; i < low.length; i++) low[i] = y += k * (low[i]! - y)
  y = low[low.length - 1] ?? 0
  for (let i = low.length - 1; i >= 0; i--) low[i] = y += k * (low[i]! - y)
  const sum = new Float64Array(low.length + 1)
  for (let i = 0; i < low.length; i++) sum[i + 1] = sum[i]! + low[i]! * low[i]!
  return sum
}

function match(a: number[], b: number[]): number {
  const mean = (v: number[]) => v.reduce((x, y) => x + y, 0) / v.length
  const ma = mean(a)
  const mb = mean(b)
  let ab = 0
  let aa = 0
  let bb = 0
  for (let i = 0; i < a.length; i++) {
    ab += (a[i]! - ma) * (b[i]! - mb)
    aa += (a[i]! - ma) ** 2
    bb += (b[i]! - mb) ** 2
  }
  return aa && bb ? ab / Math.sqrt(aa * bb) : 0
}

export interface Decoded {
  /** Mono. */
  sound: Float32Array
  rate: number
  /** Where the sound starts, in seconds of the track, and how much it was sped up. */
  from: number
  tempo: number
}

/** Seconds to add to a place in the decoded sound so it is where Rekordbox has it, around `at` (seconds of the track);
 *  null when what is there does not look enough like the waveform to say. */
export function lagAt({ sound, rate, from, tempo }: Decoded, low: ArrayLike<number>, at: number): number | null {
  const first = Math.max(0, Math.round((at - WINDOW / 2) * DETAIL_HZ))
  const count = Math.min(low.length - first, WINDOW * DETAIL_HZ)
  if (count < DETAIL_HZ) return null
  const reach = REACH_MS / 1000
  const head = (first / DETAIL_HZ - from) / tempo - reach - 0.05
  const tail = ((first + count) / DETAIL_HZ - from) / tempo + reach + 0.05
  const start = Math.max(0, Math.round(head * rate))
  const sum = lowSum(sound.subarray(start, Math.min(sound.length, Math.round(tail * rate))), rate)
  const level = (a: number, b: number): number => {
    const i = Math.max(0, Math.min(sum.length - 1, Math.round(a * rate) - start))
    const j = Math.max(0, Math.min(sum.length - 1, Math.round(b * rate) - start))
    return j > i ? Math.sqrt((sum[j]! - sum[i]!) / (j - i)) : 0
  }
  const want = Array.from({ length: count }, (_, i) => low[first + i]!)
  let best = { r: 0, ms: 0 }
  for (let ms = -REACH_MS; ms <= REACH_MS; ms++) {
    const got = want.map((_, i) => {
      // each point of the waveform is the sound around it, half a point each side
      const t = (first + i - 0.5) / DETAIL_HZ
      const a = (t - from) / tempo + ms / 1000
      return level(a, a + 1 / DETAIL_HZ / tempo)
    })
    const r = match(want, got)
    if (r > best.r) best = { r, ms }
  }
  return best.r >= 0.5 && Math.abs(best.ms) < REACH_MS ? best.ms / 1000 : null
}

export interface Alignment {
  lag: number
  /** How far apart the places measured are; over 10 ms one shift cannot put them all right. */
  spread: number
}

/** Three places of the part that sounds. `otherwise`: the shift known for the file's format, when none can be measured. */
export function align(decoded: Decoded, low: ArrayLike<number>, places: number[], otherwise: number): Alignment {
  const read = places.map((at) => lagAt(decoded, low, at)).filter((v): v is number => v !== null).sort((a, b) => a - b)
  if (!read.length) return { lag: otherwise, spread: 0 }
  return { lag: read[(read.length - 1) >> 1]!, spread: read[read.length - 1]! - read[0]! }
}
