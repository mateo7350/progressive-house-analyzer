// «Encastrar fragmentos»: what the screen says about a mix: each correction with its place on the waveform, why the
// score is what it is, and the one change that would raise it most. The words are the catalog's; the facts, encastre.js's.
import { fitColors } from '../../../app/theme'
import { T } from '../../../texts'
import { lugar, MINIMO, queCambia, suenan, UNION, type Color, type Energia, type Evaluacion, type Mezcla, type Pieza, type Ronda } from './encastre'
import { marks, soundZone, type Play, type Result } from './fitPlay'

const t = T.mixTrainer.fitFragments

export const LIME = fitColors.lime

export const cualDe = (esA: boolean): 'A' | 'B' => (esA ? 'A' : 'B')

/** Half quadratures as quadratures: 3 → «1½». */
export function quads(h: number): string {
  const whole = Math.floor(h / 2)
  const half = h % 2 ? t.medio : ''
  return whole ? `${whole}${half}` : half || '0'
}
export const inQuads = (h: number): string => t.cuad(quads(h), h <= 2)

const list = (items: string[]): string => (items.length < 2 ? items.join('') : items.slice(0, -1).join(t.coma) + t.y + items[items.length - 1]!)
const upper = (s: string): string => s.replace(/^./, (c) => c.toUpperCase())
const lower = (s: string): string => s.replace(/^./, (c) => c.toLowerCase())

const piecesOf = (r: Ronda, esA: boolean): Pieza[] => (esA ? r.pa : r.pb)

/** «Main 2»: the second fragment of the Main. */
export function fragmentName(r: Ronda, esA: boolean, at: { de: number; s: number }): string {
  const same = piecesOf(r, esA).filter((p) => p.s === at.s)
  const i = same.findIndex((p) => at.de >= p.de && at.de < p.a)
  return t.sections[at.s]! + (same.length > 1 ? ` ${i + 1}` : '')
}

/** Why a fragment starts at x, as it is seen: blue, orange and white. */
function why(r: Ronda, esA: boolean, x: number): string {
  const { suben, bajan, seccion } = queCambia(esA ? r.A : r.B, x)
  const out: string[] = []
  const word = (band: string) => t.bandas[band]!
  if (suben.length) out.push(t.sube(suben.length > 1, list(suben.map(word))))
  if (bajan.length) out.push(t.baja(bajan.length > 1, list(bajan.map(word))))
  if (seccion > 0) out.push(t.arranca(t.laSeccion(seccion)))
  return upper(list(out))
}

export interface Correction {
  id: number
  esA: boolean
  ok: boolean
  /** The span it paints, where its circle goes, the lines of where it should be and where it was put. */
  de: number
  a: number
  en: number
  lin: number[]
  desde: number[]
  title: string
  text: string
  /** 0 when it was right: those carry a tick instead of a number. */
  n: number
  color: string
}
type Draft = Omit<Correction, 'id' | 'n' | 'color'>

/** One mark against where it goes. */
function one(esA: boolean, v: number, va: number, title: string, right: string, wrong: string): Draft {
  const ok = v === va
  return { esA, ok, de: Math.min(v, va), a: Math.max(v, va), en: va, lin: ok ? [] : [va], desde: ok ? [] : [v], title, text: ok ? right : t.quedo(inQuads(Math.abs(v - va)), v < va) + wrong }
}

function pivotDrafts(r: Ronda, f: Play): Draft[] {
  const [sa, sb] = UNION[r.que]
  const a = t.terminaEnLetra(t.terminaA[r.que], t.letters[sa]!)
  const b = t.arrancaEnLetra(t.laSeccion(sb), t.letters[sb]!)
  return [
    one(true, f.piv!.a, f.pa!, t.correccionPivot('A'), t.ahi(a), t.vaDonde(a)),
    one(false, f.piv!.b, f.pb!, t.correccionPivot('B'), t.ahi(b), t.vaDonde(b)),
  ]
}

function playDrafts(f: Play): Draft[] {
  const { v } = f.played!
  return [one(true, v, f.p!, t.play, t.playSale, v > f.p! ? t.playTarde : t.playTemprano)]
}

function closeDrafts(r: Ronda, f: Play): Draft[] {
  const { pa, pb } = marks(f)
  const where = (c: number): string => {
    if (c < r.B.fin && r.pb.some((p) => p.de === c)) return t.cambiaB(lower(why(r, false, c)))
    if (c - pb === r.A.fin - pa) return t.terminaAsolo
    return r.pa.some((p) => p.de === pa + c - pb) ? t.cambiaA(lower(why(r, true, pa + c - pb))) : t.cambiaBSolo
  }
  const { v, por } = f.closed!
  const goes = where(f.c!)
  return [one(false, v, f.c!, t.cierre, t.saleDonde(goes), t.porQueNo[por] + t.vaDonde(`${goes}.`))]
}

function fragmentDrafts(r: Ronda, f: Play): Draft[] {
  const out: Draft[] = []
  for (const esA of [true, false]) {
    const read = f.read![cualDe(esA)]
    const [z0, z1] = soundZone(r, f, esA)
    const track = esA ? r.A : r.B
    const own: Draft[] = []
    const named = (p: Pieza) => t.nombreDeTrack(fragmentName(r, esA, p), cualDe(esA))
    const within = (p: Pieza): [number, number] => [Math.max(p.de, z0), Math.min(p.a, z1)]
    const because = (x: number) => (x > 0 && x < track.fin ? t.dosPuntos(lower(why(r, esA, x))) : '')
    for (const m of read.mal) {
      const p = m.ps[0]!
      const de = within(p)[0]
      const a = within(m.ps[m.ps.length - 1]!)[1]
      const base = { esA, ok: false, de, a, desde: [] as number[] }
      if ('corte' in m) own.push({ ...base, en: m.corte[0]!, lin: m.corte, title: named(p), text: t.unSolo })
      else if ('junto' in m) {
        const names = list(m.ps.map((q) => fragmentName(r, esA, q)))
        own.push({ ...base, en: m.junto[0]!, lin: m.junto, title: t.nombreDeTrack(names, cualDe(esA)), text: t.sonVarios(m.ps.length, because(m.junto[0]!)) })
      } else {
        const goes = (end: 'inicio' | 'final', d: number, x: number) => t.elVa(end, inQuads(Math.abs(d)), d < 0, because(x))
        own.push({
          ...base, en: m.da ? a : de, lin: [...(m.di ? [de] : []), ...(m.da ? [a] : [])], desde: [m.da ? m.u.a : m.u.de], title: named(p),
          // nothing to move: another one marked from the same place took its turn
          text: [m.di ? goes('inicio', m.di, p.de) : '', m.da ? goes('final', m.da, p.a) : ''].filter(Boolean).join(' ') || t.dosDesdeAhi,
        })
      }
    }
    for (const p of read.falta) {
      const [de, a] = within(p)
      own.push({ esA, ok: false, de, a, en: (de + a) / 2, lin: [de, a], desde: [], title: named(p), text: t.faltoMarcarlo })
    }
    for (const u of read.sobra) own.push({ esA, ok: false, de: u.de, a: u.a, en: (u.de + u.a) / 2, lin: [], desde: [], title: t.unoDeMasEn(cualDe(esA)), text: t.noEsFragmento })
    out.push(...own.sort((x, y) => x.de - y.de))
  }
  return out
}

/** The corrections of the step on screen; none before it is confirmed. */
export function corrections(r: Ronda, f: Play): Correction[] {
  const drafts = f.step === 'pivot' && f.piv ? pivotDrafts(r, f)
    : f.step === 'play' && f.played ? playDrafts(f)
      : f.step === 'close' && f.closed ? closeDrafts(r, f)
        : f.step === 'frag' && f.read ? fragmentDrafts(r, f)
          : []
  let n = 0
  return drafts.map((d, i) => (d.ok ? { ...d, id: i + 1, n: 0, color: LIME } : (n++, { ...d, id: i + 1, n, color: fitColors.corrections[(n - 1) % fitColors.corrections.length]! })))
}

/** The fragments that sound, for the panel's explanation and the marks on the waveforms. */
export const sounding = (r: Ronda, f: Play, esA: boolean): Pieza[] => suenan(r, marks(f), esA)

// ------------------------------------------------------------------------------------------------ why that score
export interface Reason { tone: 'ok' | 'ojo' | 'mal'; text: string; pairs?: { text: string; a: Color; b: Color }[] }
export interface Reasons { intencion: Reason[]; encastre: Reason[]; colores: Reason[]; loops: Reason[] }

const said = (tone: Reason['tone'], text: string): Reason => ({ tone, text })

/** «el Main 2 de A». */
function theFragment(r: Ronda, who: 'A' | 'B', i: number): string {
  const pieces = piecesOf(r, who === 'A')
  const p = pieces[i]!
  const same = pieces.filter((x) => x.s === p.s)
  return t.fragDe(t.laSeccion(p.s), same.length > 1 ? same.indexOf(p) + 1 : null, who)
}

const loopCount = (loops: Mezcla['la']): number => (Array.isArray(loops) ? loops.length : Object.values(loops).filter(Boolean).length)

function intention(r: Ronda, que: Energia, m: Mezcla, e: Evaluacion): Reason[] {
  const [sa, sb] = UNION[que]
  const ofA = t.deA(t.laSeccion(sa))
  const startsB = t.deArranca(upper(t.laSeccion(sb)))
  const did = e.hizo ? t.asiEnergia(t.cambia[e.hizo]) : ''
  const out: Reason[] = [
    e.sola ? said('ojo', t.unenSola)
      : e.d === 0 ? said('ok', t.justoCon(startsB, ofA))
        : e.d === null ? said('mal', (m.p > r.A.sec[sa]! ? t.entraTarde(ofA) : t.saleAntes) + did)
          : said(Math.abs(e.d) <= 2 ? 'ojo' : 'mal', t.antesQue(startsB, inQuads(Math.abs(e.d)), e.d < 0, ofA) + did),
  ]
  if (e.k) out.push(said('mal', t.bCorrido(t.pulsos(Math.abs(e.k)))))
  return out
}

function fit(e: Evaluacion): Reason[] {
  const together = e.ev.filter((x) => x.a && x.b).length
  const out: Reason[] = [
    e.k ? said('mal', t.nadaCaeJunto(t.pulsos(Math.abs(e.k))))
      : together === e.ev.length ? said('ok', t.siempreJuntos)
        : said(together ? 'ojo' : 'mal', t.cambianJuntos(together, e.ev.length)),
  ]
  if (e.enMain && !e.k) out.push(said('mal', t.valeLaMitad))
  if (e.largo < MINIMO) out.push(said('mal', t.suenanPoco(inQuads(e.largo))))
  return out
}

function colours(r: Ronda, e: Evaluacion): Reason[] {
  const pairs = new Map<string, { a: Color; b: Color }>()
  let clash = 0
  e.col.forEach((x, h) => {
    if (x !== 0) return
    clash++
    const a = r.A.col[lugar(e.ta, h)]!
    const b = r.B.col[lugar(e.tb, h)]!
    pairs.set(a === 'voz' ? t.dosVoces : t.colorCon(t.colores[a]!, t.colores[b]!), { a, b })
  })
  if (clash) return [{ tone: 'mal', text: t.chocan(clash <= 2, inQuads(clash)), pairs: [...pairs].map(([text, p]) => ({ text, ...p })) }]
  const risky = e.col.filter((x) => x === 0.8).length
  return [risky ? said('ojo', t.riesgoBajo(inQuads(risky))) : said('ok', t.vanBien)]
}

function loopReasons(r: Ronda, m: Mezcla, e: Evaluacion, short: boolean): Reason[] {
  const faults = [...new Set(e.fallas.map((x) => (x.por === 'main' ? t.mainNunca(theFragment(r, x.quien, x.i))
    : x.por === 'largo' ? t.loopLargo(x.pide!, theFragment(r, x.quien, x.i))
      : x.por === 'voz' ? t.loopConVoz
        : x.quien === 'A' ? t.loopEnA : t.loopEnB)))]
  const out = faults.map((text) => said('mal', text))
  if (short) out.push(said('ojo', e.k ? t.cortosSeCorren : t.cortosSeCompensan))
  if (!out.length) out.push(said('ok', loopCount(m.la) + loopCount(m.lb) ? t.loopsBien : t.sinLoops))
  return out
}

/** `shortLoops`: the mix shown is the marked one and it has loops of 4 or 8 beats. */
export function reasons(r: Ronda, m: Mezcla, e: Evaluacion, shortLoops: boolean): Reasons {
  return { intencion: intention(r, r.que, m, e), encastre: fit(e), colores: colours(r, e), loops: loopReasons(r, m, e, shortLoops) }
}

export function theChange(r: Ronda, change: NonNullable<Result['change']>): string {
  const sentence = (): string => {
    if (change.que === 'k') return t.sacaCortos
    if (change.que === 'p' || change.que === 'c') {
      const v = change.v as number
      return (change.que === 'p' ? t.ponePlay : t.poneCierre)(inQuads(Math.abs(v)), v < 0)
    }
    const who = change.que === 'la' ? 'A' : 'B'
    const [i, l] = change.v as [number, number | { l: number }]
    if (i < 0) return t.sacaLoopSuelto((l as { l: number }).l * 16, who)
    return l ? t.poneLoop((l as number) * 16, theFragment(r, who, i)) : t.sacaleLoop(theFragment(r, who, i))
  }
  return `${upper(sentence())}.`
}
