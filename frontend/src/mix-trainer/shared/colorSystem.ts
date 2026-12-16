// The colour code of PHA's memory cues as the colour games (5 and 6) teach it: one meaning per colour — Neutro, Voz or
// one of six harmonic arcs. tests/test_color_games_match_pha.py holds this list to the tables the app writes with
// (HARMONIC_COMPAT_STATE_COLOR_BY_BITS and harmonic_comment_v1.ARC_TEXT). Which arcs mix with which is NOT here: it
// lives inside game 6, the only screen allowed to say it.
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
  { name: 'RED', hex: '#e64b4b', bits: '100', title: 'Rojo', keys: 'F/C · Dm/Am', camelot: '7–8', help: 'Arco de Fa y Do.' },
  { name: 'ORANGE', hex: '#e88635', bits: '200', title: 'Naranja', keys: 'G/D · Em/Bm', camelot: '9–10', help: 'Arco de Sol y Re.' },
  { name: 'YELLOW', hex: '#e2bc2d', bits: '300', title: 'Amarillo', keys: 'A/E · F#m/Dbm', camelot: '11–12', help: 'Arco de La y Mi.' },
  { name: 'AQUAMARINE', hex: '#25cdb4', bits: '400', title: 'Aqua', keys: 'B/F# · Abm/Ebm', camelot: '1–2', help: 'Arco de Si y Fa#.' },
  { name: 'BLUE', hex: '#3777dd', bits: '500', title: 'Azul', keys: 'Db/Ab · Bbm/Fm', camelot: '3–4', help: 'Arco de Reb y Lab.' },
  { name: 'PURPLE', hex: '#9b59c8', bits: '600', title: 'Violeta', keys: 'Eb/Bb · Cm/Gm', camelot: '5–6', help: 'Arco de Mib y Sib.' },
  { name: 'GREEN', hex: '#31b65b', bits: '000', title: 'Verde', keys: null, camelot: null, help: 'Neutro: sin un arco claro.' },
  { name: 'PINK', hex: '#e86eae', bits: '010', title: 'Rosa', keys: null, camelot: null, help: 'Voz: algo cantado que chocaría con otra voz. Dos voces a la vez chocan.' },
]

/** The six arcs, in the order of the wheel. */
export const ARCS: MixColor[] = COLORS.filter((c) => c.keys !== null)

/** What a colour means, without naming the colour (an answer button must not give it away). */
export function meaningLabel(color: MixColor): string {
  if (color.keys) return color.keys
  return color.name === 'PINK' ? 'Voz' : 'Neutro'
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
