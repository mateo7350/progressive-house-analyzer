// Shared M/V/R color system for the color-practice games (5 and 6) - Melodía V1's scheme (2026-10-01, see
// docs/MELODY_V1.md), used for every Memory Cue of a track with stored melody evidence. Pure data + pure functions
// only - no game state here. Deliberately duplicates the 8 hex values already in games/game4/memoryCueColors.ts
// rather than importing from it: game4 is an existing, frozen game and must stay untouched, including its exports'
// shape and usage surface - it still teaches the older H/V/R (Armonía/Voz/Ritmo) scheme, which real tracks without
// stored melody evidence still use (see docs/MELODY_V1.md), so that game was left as it is here.
export type MvrLetter = 'M' | 'V' | 'R'

export interface MixColor {
  name: string
  hex: string
  letters: MvrLetter[]
}

export const ALL_LETTERS: MvrLetter[] = ['M', 'V', 'R']

export const LETTER_LABEL: Record<MvrLetter, string> = {
  M: 'Melodía',
  V: 'Voz',
  R: 'Ritmo',
}

/** One plain-language sentence per component - what a DJ actually hears, no model/threshold jargon. Shown on each
 * game's setup screen (a "qué significa cada letra" glossary), never during play. */
export const LETTER_HELP: Record<MvrLetter, string> = {
  M: 'Una línea melódica que se reconoce: un lead, un hook, un riff protagonista o una melodía cantada. No cuenta un bajo, un pad sostenido ni una sola nota repetida.',
  V: 'Voz cantada o hablada, incluidos coros.',
  R: 'El groove del tema: kick y percusión llevando el pulso.',
}

// M=Melodía, V=Voz, R=Ritmo. Matches MELODY_STATE_COLOR_BY_BITS in src/rekordbox_memorycue_colors.py: state bits
// "MVR", each color's `letters` are exactly the bits that are '1'. Only ORANGE and PURPLE differ from the older
// H/V/R table (PRODUCT_STATE_COLOR_BY_BITS) - everywhere else melody simply takes harmony's old place.
export const COLORS: MixColor[] = [
  { name: 'GREEN', hex: '#31b65b', letters: [] },
  { name: 'AQUAMARINE', hex: '#25cdb4', letters: ['R'] },
  { name: 'PINK', hex: '#e86eae', letters: ['V'] },
  { name: 'PURPLE', hex: '#9b59c8', letters: ['V', 'R'] },
  { name: 'YELLOW', hex: '#e2bc2d', letters: ['M'] },
  { name: 'BLUE', hex: '#3777dd', letters: ['M', 'R'] },
  { name: 'ORANGE', hex: '#e88635', letters: ['M', 'V'] },
  { name: 'RED', hex: '#e64b4b', letters: ['M', 'V', 'R'] },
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
    const atI = out[i] as T
    out[i] = out[j] as T
    out[j] = atI
  }
  return out
}

export function pickRandom<T>(items: T[]): T {
  return items[Math.floor(Math.random() * items.length)] as T
}
