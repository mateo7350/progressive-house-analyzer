// «Encastrar fragmentos»: from half quadratures to seconds of the track and back, following its own grid.

/** Seconds of a point given in half quadratures (it may fall between two). */
export function timeAt(half: number[], h: number): number {
  const i = Math.max(0, Math.min(half.length - 2, Math.floor(h)))
  return half[i]! + (h - i) * (half[i + 1]! - half[i]!)
}

/** Where a second of the track falls, in half quadratures, between 0 and the last one. */
export function quadAt(half: number[], seconds: number): number {
  const fin = half.length - 1
  if (seconds <= half[0]!) return 0
  if (seconds >= half[fin]!) return fin
  let i = 0
  while (seconds >= half[i + 1]!) i++
  return i + (seconds - half[i]!) / (half[i + 1]! - half[i]!)
}
