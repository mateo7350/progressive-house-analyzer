// «Encastrar fragmentos»: what has been marked in one mix, and what each touch does to it. Pure: it takes the state and
// gives the next one. Which answer is right and what a mix is worth comes from encastre.js, never from here.
// Everything is in half quadratures (h).
import {
  bloques, casan, corrigeCierre, corrigePlay, cuentaFragmentos, evalua, mezclaDe, revisaFragmentos, unCambio, vaPivot, zona,
  type Bloque, type Correccion, type Evaluacion, type Marcas, type Match, type Mezcla, type Revision, type Ronda,
} from './encastre'

export const STEPS = ['pivot', 'play', 'close', 'frag', 'mezcla'] as const
type Step = (typeof STEPS)[number]
export const LOOPS = [0, 4, 8, 16, 32, 64] as const

interface Frag { id: number; de: number; a: number | null }
export type FragKey = 'ma' | 'mb'
export type Point = 'pa' | 'pb' | 'p' | 'c'
interface End { k: FragKey; id: number; end: 'de' | 'a' }
export interface Union { a: string; b: string }

export interface Play {
  step: Step
  pa: number | null
  pb: number | null
  p: number | null
  c: number | null
  ma: Frag[]
  mb: Frag[]
  loops: Record<string, number>
  une: Union[]
  /** The A fragment waiting for its match, and the one whose loop menu is open. */
  sel: string
  menu: string
  notice: '' | 'a' | 'b'
  /** The mark the arrows move: the last one placed. */
  moved: Point | End | null
  /** The fragment end chosen with «Inicio» / «Final», and the one held by the mouse. */
  edit: End | null
  hand: End | null
  nextId: number
  /** Which correction is picked (its id), -1 none. */
  cor: number
  /** What was marked and what it was corrected to; null while the step is not confirmed. */
  piv: { a: number; b: number; ok: number } | null
  played: Correccion | null
  closed: Correccion | null
  read: { A: Revision; B: Revision } | null
  /** Where each detail waveform looks. */
  focusA: number
  focusB: number
}

export const newPlay = (): Play => ({
  step: 'pivot', pa: null, pb: null, p: null, c: null, ma: [], mb: [], loops: {}, une: [], sel: '', menu: '', notice: '', moved: null, edit: null, hand: null,
  nextId: 1, cor: -1, piv: null, played: null, closed: null, read: null, focusA: 0, focusB: 0,
})

/** The marks as numbers, for the steps after they are all in. */
export const marks = (f: Play): Marcas => ({ pa: f.pa ?? 0, pb: f.pb ?? 0, p: f.p ?? 0, c: f.c ?? 0 })

/** What a touch on that deck's overview places now; null: nothing. */
export function field(f: Play, esA: boolean): Point | FragKey | null {
  if (f.step === 'pivot') return f.piv ? null : esA ? 'pa' : 'pb'
  if (f.step === 'play') return esA && !f.played ? 'p' : null
  if (f.step === 'close') return esA || f.closed ? null : 'c'
  if (f.step === 'frag') return f.read ? null : esA ? 'ma' : 'mb'
  return null
}

const deckOf = (key: Point | FragKey): boolean => key === 'pa' || key === 'p' || key === 'ma'

function limit(r: Ronda, f: Play, key: Point | FragKey, h: number): number {
  const [lo, hi] = key === 'c' ? [(f.pb ?? 0) + 1, r.B.fin]
    : key === 'p' ? [0, f.pa ?? r.A.fin]
      : key === 'pa' ? [1, r.A.fin - 1]
        : key === 'pb' ? [1, r.B.fin - 1]
          : [0, key === 'ma' ? r.A.fin : r.B.fin]
  return Math.max(lo, Math.min(hi, h))
}

const look = (esA: boolean, h: number): Partial<Play> => (esA ? { focusA: h } : { focusB: h })

/** A touch on an overview: press marks, drag moves, release leaves it there. A fragment takes its start first and then
 *  its end; with «Inicio» / «Final» chosen, that end is the one that moves. `at` is in half quadratures, not rounded. */
export function touch(r: Ronda, f: Play, esA: boolean, at: number, phase: 'down' | 'move' | 'up'): Play {
  const key = field(f, esA)
  if (!key) return f
  const h = limit(r, f, key, Math.round(at))
  if (key !== 'ma' && key !== 'mb') return phase === 'up' ? f : { ...f, [key]: h, moved: key, ...look(esA, h) }

  let next = f
  if (phase === 'down') {
    const list = f[key]
    const open = list.find((y) => y.a === null)
    const hand: End = f.edit?.k === key ? f.edit : open ? { k: key, id: open.id, end: 'a' } : { k: key, id: f.nextId, end: 'de' }
    if (!list.some((y) => y.id === hand.id)) {
      return { ...f, [key]: [...list, { id: f.nextId, de: h, a: null }], nextId: f.nextId + 1, hand, moved: hand, ...look(esA, h) }
    }
    next = { ...f, hand }
  }
  const hand = next.hand
  if (!hand || hand.k !== key) return next
  if (phase !== 'up') return { ...next, [key]: next[key].map((y) => (y.id === hand.id ? { ...y, [hand.end]: h } : y)), moved: hand, ...look(esA, h) }

  // released: an end before its start swaps them; a start on top of the end leaves the fragment open
  let moved: End = hand
  const list = next[key].map((y) => {
    if (y.id !== hand.id || y.a === null) return y
    if (y.a === y.de) {
      moved = { k: key, id: y.id, end: 'de' }
      return { ...y, a: null }
    }
    if (y.a < y.de) {
      moved = { k: key, id: y.id, end: hand.end === 'a' ? 'de' : 'a' }
      return { ...y, de: y.a, a: y.de }
    }
    return y
  })
  return { ...next, [key]: list.sort((a, b) => a.de - b.de), hand: null, edit: null, moved }
}

/** ← → move the last mark by half a quadrature. */
export function nudge(r: Ronda, f: Play, d: 1 | -1): Play {
  const moved = f.moved
  if (!moved || f.hand) return f
  if (typeof moved === 'string') {
    const esA = deckOf(moved)
    const at = f[moved]
    if (field(f, esA) !== moved || at === null) return f
    const h = limit(r, f, moved, at + d)
    return { ...f, [moved]: h, ...look(esA, h) }
  }
  const { k, id, end } = moved
  const y = f[k].find((z) => z.id === id)
  const at = y?.[end]
  if (!y || at === null || at === undefined || field(f, k === 'ma') !== k) return f
  const h = limit(r, f, k, at + d)
  if (y.a !== null && (end === 'de' ? h >= y.a : h <= y.de)) return f
  return { ...f, [k]: f[k].map((z) => (z === y ? { ...z, [end]: h } : z)), ...look(k === 'ma', h) }
}

export function chooseEnd(f: Play, k: FragKey, id: number, end: 'de' | 'a'): Play {
  const at = f[k].find((z) => z.id === id)?.[end]
  const chosen = f.edit?.id === id && f.edit.end === end
  return { ...f, edit: chosen ? null : { k, id, end }, moved: { k, id, end }, ...(at === null || at === undefined ? {} : look(k === 'ma', at)) }
}

export const removeFrag = (f: Play, k: FragKey, id: number): Play => ({ ...f, [k]: f[k].filter((y) => y.id !== id), edit: null, moved: null })

/** Whether the step's main button can be pressed. */
export function ready(f: Play): boolean {
  if (f.step === 'pivot') return f.piv !== null || (f.pa !== null && f.pb !== null)
  if (f.step === 'play') return f.played !== null || f.p !== null
  if (f.step === 'close') return f.closed !== null || (f.c !== null && f.c > (f.pb ?? 0))
  if (f.step === 'frag') return f.read !== null || [...f.ma, ...f.mb].every((y) => y.a !== null)
  return true
}

const clean = { moved: null, edit: null, hand: null, cor: -1 } as const
const marked = (list: Frag[]): { id: number; de: number; a: number }[] => list.flatMap((y) => (y.a === null ? [] : [{ id: y.id, de: y.de, a: y.a }]))

/** The step's main button: the first press corrects what was marked, the next one goes on to the next step. */
export function confirm(r: Ronda, f: Play): Play {
  if (!ready(f)) return f
  if (f.step === 'pivot') {
    if (f.piv) return { ...f, ...clean, step: 'play' }
    const a = vaPivot(r, true)
    const b = vaPivot(r, false)
    return { ...f, ...clean, pa: a, pb: b, piv: { a: f.pa!, b: f.pb!, ok: Number(f.pa === a) + Number(f.pb === b) }, focusA: a, focusB: b }
  }
  if (f.step === 'play') {
    if (f.played) return { ...f, ...clean, step: 'close' }
    const played = corrigePlay(r, marks(f))
    return { ...f, ...clean, p: played.va, played, focusA: played.va }
  }
  if (f.step === 'close') {
    if (f.closed) return { ...f, ...clean, step: 'frag', ma: [], mb: [], read: null }
    const closed = corrigeCierre(r, marks(f))
    return { ...f, ...clean, c: closed.va, closed, focusB: closed.va }
  }
  if (f.step === 'frag') {
    if (f.read) return { ...f, ...clean, step: 'mezcla', sel: '', menu: '', notice: '' }
    return { ...f, ...clean, read: { A: revisaFragmentos(r, marks(f), true, marked(f.ma)), B: revisaFragmentos(r, marks(f), false, marked(f.mb)) } }
  }
  return f
}

export const backToFragments = (f: Play): Play => ({ ...f, ...clean, step: 'frag', sel: '', menu: '', notice: '' })

// ---------------------------------------------------------------------------------------------- loops and matches
export const allBlocks = (r: Ronda, f: Play): Bloque[] => [...bloques(r, marks(f), true), ...bloques(r, marks(f), false)]

const matched = (f: Play, a: string, b: string): boolean => f.une.some((u) => u.a === a && u.b === b)

/** A fragment is touched: an A one opens its loop menu and waits for its match; a B one matches the waiting A and opens
 *  its own menu. Touching again the one whose menu is open closes it. */
export function pick(r: Ronda, f: Play, id: string): Play {
  const block = allBlocks(r, f).find((x) => x.id === id)
  if (!block) return f
  const menu = f.menu === id && (block.esA || !f.sel) ? '' : id
  const une = !block.esA && f.sel && !matched(f, f.sel, id) ? [...f.une, { a: f.sel, b: id }] : f.une
  return { ...f, menu, notice: '', sel: block.esA ? id : f.sel, une, ...look(block.esA, block.de) }
}

/** The same, from a point of an overview. */
export function pickAt(r: Ronda, f: Play, esA: boolean, at: number): Play {
  const fin = (esA ? r.A : r.B).fin
  const h = Math.max(0, Math.min(fin - 1, Math.floor(at)))
  const block = bloques(r, marks(f), esA).find((y) => h >= y.de && h < y.a)
  return block ? pick(r, f, block.id) : { ...f, menu: '', notice: esA ? 'a' : 'b' }
}

/** Closing the menu, with the loop chosen or without touching it. After an A one comes B; after a B one, the next A. */
export function closeMenu(f: Play, loop?: number): Play {
  if (!f.menu) return f
  const loops = loop === undefined ? f.loops : { ...f.loops, [f.menu]: loop }
  return { ...f, loops, menu: '', sel: f.menu.startsWith('A') ? f.sel : '' }
}

export const removeMatch = (f: Play, union: Union): Play => ({ ...f, une: f.une.filter((z) => z !== union) })

/** Which deck takes the next touch. */
export function turn(f: Play): boolean {
  if (f.menu) return f.menu.startsWith('A')
  return !(f.sel && !f.une.some((u) => u.a === f.sel))
}

/** The number of the match a fragment is in (those that share one carry the same), 0 none. */
export function matchNumbers(une: Union[]): (id: string) => number {
  const groups: Set<string>[] = []
  for (const u of une) {
    const [first, ...rest] = groups.filter((g) => g.has(u.a) || g.has(u.b))
    if (!first) {
      groups.push(new Set([u.a, u.b]))
      continue
    }
    first.add(u.a).add(u.b)
    for (const other of rest) {
      other.forEach((id) => first.add(id))
      groups.splice(groups.indexOf(other), 1)
    }
  }
  return (id) => groups.findIndex((g) => g.has(id)) + 1
}

// ---------------------------------------------------------------------------------------------------- the result
type Missing = 'pivot' | 'play' | 'close' | 'apart'
export interface Result {
  /** What was marked, when it can be scored; the best mix known is the one to compare with. */
  mine: { m: Mezcla; e: Evaluacion } | null
  change: ReturnType<typeof unCambio>
  matches: Match[]
  missing: Missing | null
  late: boolean
  /** The round with its best mix: a marked one that beats it becomes it. */
  round: Ronda
}

export function evaluate(r: Ronda, f: Play, late: boolean): Result {
  const missing: Missing | null = f.pa === null || f.pb === null ? 'pivot' : f.p === null ? 'play' : f.c === null ? 'close' : null
  const m = missing ? null : mezclaDe(r, marks(f), f.loops)
  const e = m && evalua(r.A, r.B, r.pa, r.pb, r.que, m, 2)
  const round = m && e && e.total > r.top.e.total ? { ...r, top: { m, e, n: 0, vale: e.total } } : r
  return {
    mine: m && e ? { m, e } : null,
    change: m && e && e.total < round.top.e.total ? unCambio(r.A, r.B, r.pa, r.pb, r.que, m) : null,
    matches: m && e ? casan(r, marks(f), m, f.une) : [],
    missing: missing ?? (e ? null : 'apart'),
    late,
    round,
  }
}

/** Pivots, play and close well placed, of 4. null: the pivots were never confirmed. */
export const marksRight = (f: Play): number | null => (f.piv ? f.piv.ok + Number(f.played?.ok ?? false) + Number(f.closed?.ok ?? false) : null)

export const fragmentCount = (f: Play): [right: number, total: number, extra: number] | null => (f.read ? cuentaFragmentos(f.read.A, f.read.B) : null)

/** The part of each track that sounds in the mix. */
export const soundZone = (r: Ronda, f: Play, esA: boolean): [number, number] => zona(r, marks(f), esA)

/** «Corregir esta»: back to the first step not yet done, keeping what was marked. */
export function again(f: Play): Play {
  const step: Step = !f.piv ? 'pivot' : !f.played ? 'play' : !f.closed ? 'close' : f.read ? 'mezcla' : 'frag'
  return { ...f, ...clean, step, sel: '', menu: '', notice: '' }
}
