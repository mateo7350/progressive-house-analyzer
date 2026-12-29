// The six arcs drawn as a ring, for the wheel of «Qué significa cada color» and for the one of game 6: the first arc is
// centred at the top, the others follow like a clock, with a thin gap between neighbours. Angles are degrees clockwise
// from the top; `c` is the centre of the square drawing.
export const ARC_STEP = 60
export const ARC_HALF = 28.5

export function polar(c: number, r: number, deg: number): { x: number; y: number } {
  const rad = ((deg - 90) * Math.PI) / 180
  return { x: c + r * Math.cos(rad), y: c + r * Math.sin(rad) }
}

/** A slice of the ring between two radii and two angles. */
export function arcSector(c: number, outer: number, inner: number, from: number, to: number): string {
  const at = (deg: number, r: number) => { const p = polar(c, r, deg); return `${p.x.toFixed(2)} ${p.y.toFixed(2)}` }
  return `M ${at(from, outer)} A ${outer} ${outer} 0 0 1 ${at(to, outer)} L ${at(to, inner)} A ${inner} ${inner} 0 0 0 ${at(from, inner)} Z`
}
