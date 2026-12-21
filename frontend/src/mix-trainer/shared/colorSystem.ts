// The colour code of PHA's memory cues as the colour games (5 and 6) teach it: one meaning per colour — Neutro, Voz or
// one of six harmonic arcs. tests/test_color_games_match_pha.py holds this list to the tables the app writes with
// (HARMONIC_COMPAT_STATE_COLOR_BY_BITS and harmonic_comment_v1.ARC_TEXT). Which arcs mix with which is NOT here: it
// lives inside game 6, the only screen allowed to say it.
import { T } from '../../texts'
export interface MixColor {
  /** Rekordbox's colour label. */
  name: string
  hex: string
  /** HARM state bits of a cue with this colour. */
  bits: string
  title: string
  /** The arc's keys in Rekordbox's notation; null for Neutro and Voz. */
  keys: string | null
  camelot: string | null
  /** One sentence for the setup screen. */
  help: string
}

export const COLORS: MixColor[] = [
  { name: 'RED', hex: '#e64b4b', bits: '100', title: T.mixTrainer.colorSystem.rojo, keys: T.mixTrainer.colorSystem.fCDmAm, camelot: '7–8', help: T.mixTrainer.colorSystem.arcoDeFaYDo },
  { name: 'ORANGE', hex: '#e88635', bits: '200', title: T.mixTrainer.colorSystem.naranja, keys: T.mixTrainer.colorSystem.gDEmBm, camelot: '9–10', help: T.mixTrainer.colorSystem.arcoDeSolYRe },
  { name: 'YELLOW', hex: '#e2bc2d', bits: '300', title: T.mixTrainer.colorSystem.amarillo, keys: T.mixTrainer.colorSystem.aEFMDbm, camelot: '11–12', help: T.mixTrainer.colorSystem.arcoDeLaYMi },
  { name: 'AQUAMARINE', hex: '#25cdb4', bits: '400', title: T.mixTrainer.colorSystem.aqua, keys: T.mixTrainer.colorSystem.bFAbmEbm, camelot: '1–2', help: T.mixTrainer.colorSystem.arcoDeSiYFa },
  { name: 'BLUE', hex: '#3777dd', bits: '500', title: T.mixTrainer.colorSystem.azul, keys: T.mixTrainer.colorSystem.dbAbBbmFm, camelot: '3–4', help: T.mixTrainer.colorSystem.arcoDeRebYLab },
  { name: 'PURPLE', hex: '#9b59c8', bits: '600', title: T.mixTrainer.colorSystem.violeta, keys: T.mixTrainer.colorSystem.ebBbCmGm, camelot: '5–6', help: T.mixTrainer.colorSystem.arcoDeMibYSib },
  { name: 'GREEN', hex: '#31b65b', bits: '000', title: T.mixTrainer.colorSystem.verde, keys: null, camelot: null, help: T.mixTrainer.colorSystem.neutroSinUnArcoClaro },
  { name: 'PINK', hex: '#e86eae', bits: '010', title: T.mixTrainer.colorSystem.rosa, keys: null, camelot: null, help: T.mixTrainer.colorSystem.vozAlgoCantadoQueChocaria },
]

/** The six arcs, in the order of the wheel. */
export const ARCS: MixColor[] = COLORS.filter((c) => c.keys !== null)

/** What a colour means, without naming the colour (an answer button must not give it away). */
export function meaningLabel(color: MixColor): string {
  if (color.keys) return color.keys
  return color.name === 'PINK' ? T.mixTrainer.colorSystem.voz : T.mixTrainer.colorSystem.neutro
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
