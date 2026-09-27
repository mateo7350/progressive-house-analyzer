// Shared H/V/R color system for the color-practice games (5 and 6). Pure
// data + pure functions only - no game state here. Deliberately duplicates
// the 8 hex values already in games/game4/memoryCueColors.ts rather than
// importing from it: game4 is an existing, frozen game and must stay
// untouched, including its exports' shape and usage surface.
export type HvrLetter = 'H' | 'V' | 'R'

export interface MixColor {
  name: string
  hex: string
  letters: HvrLetter[]
}

export const ALL_LETTERS: HvrLetter[] = ['H', 'V', 'R']

export const LETTER_LABEL: Record<HvrLetter, string> = {
  H: 'Armonía',
  V: 'Voz',
  R: 'Ritmo',
}

// H=Armonía, V=Voz, R=Ritmo. Matches PRODUCT_STATE_COLOR_BY_BITS in
// src/rekordbox_memorycue_colors.py: state bits "HVR", each color's
// `letters` are exactly the bits that are '1'.
export const COLORS: MixColor[] = [
  { name: 'GREEN', hex: '#31b65b', letters: [] },
  { name: 'AQUAMARINE', hex: '#25cdb4', letters: ['R'] },
  { name: 'PINK', hex: '#e86eae', letters: ['V'] },
  { name: 'ORANGE', hex: '#e88635', letters: ['V', 'R'] },
  { name: 'YELLOW', hex: '#e2bc2d', letters: ['H'] },
  { name: 'BLUE', hex: '#3777dd', letters: ['H', 'R'] },
  { name: 'PURPLE', hex: '#9b59c8', letters: ['H', 'V'] },
  { name: 'RED', hex: '#e64b4b', letters: ['H', 'V', 'R'] },
]

export function letterCodeLabel(color: MixColor): string {
  return color.letters.length ? color.letters.join('+') : '—'
}

export function sharedLetterCount(a: MixColor, b: MixColor): number {
  return a.letters.filter((l) => b.letters.includes(l)).length
}

// Practice-game rule (new, specific to games 5/6 - not used anywhere else
// in the product): 0 shared letters = compatible, 1 = atención, 2+ = muy
// cargado.
export type CompatTier = 'compatible' | 'atencion' | 'cargado'

export function compatibilityTier(a: MixColor, b: MixColor): CompatTier {
  const shared = sharedLetterCount(a, b)
  if (shared === 0) return 'compatible'
  if (shared === 1) return 'atencion'
  return 'cargado'
}

export const COMPAT_TIER_LABEL: Record<CompatTier, string> = {
  compatible: 'Compatible',
  atencion: 'Atención',
  cargado: 'Muy cargado',
}

export const COMPAT_TIER_COLOR: Record<CompatTier, string> = {
  compatible: 'oklch(0.70 0.16 145)',
  atencion: 'oklch(0.78 0.16 85)',
  cargado: 'oklch(0.65 0.20 25)',
}

/** Fisher-Yates shuffle, returns a new array. */
export function shuffled<T>(items: T[]): T[] {
  const out = items.slice()
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[out[i], out[j]] = [out[j], out[i]]
  }
  return out
}

export function pickRandom<T>(items: T[]): T {
  return items[Math.floor(Math.random() * items.length)]
}
