// THE one place that says where a track stands (2026-12-23): Analizado → Secciones → Dudas → Escrito, and what comes next.
// Preparar's list, its counts, the track screen and Biblioteca all read this; none of them decides it again. Pure logic.
//
// Order of what is pending: grid / compás → sections → phrase → voice → too many cues → write. A question of an out-of-date
// plan is never shown nor counted: the plan is brought up to date first.
import { buildQueue } from './questionQueue'
import type { DudaQuestion, ReviewEntry } from './reviewLogic'
import { T } from '../texts'

export type StepKind =
  | 'importar' | 'analizar' | 'sin_analisis' | 'preparando' | 'abrir' | 'manual' | 'grilla' | 'compas' | 'secciones' | 'frase' | 'voz'
  | 'cues' | 'revisar' | 'escribir' | 'completo' | 'error'

/** The person's groups (falta / listos / completos) plus the two lines that are not: being prepared, and system errors. */
type Group = 'falta' | 'listos' | 'completos' | 'preparando' | 'error'

export interface Progress {
  group: Group
  step: StepKind
  done: { analizado: boolean; secciones: boolean; dudas: boolean; escrito: boolean }
  /** Questions of an up-to-date plan as the person will see them (adjacent voice stretches are one). */
  questions: number
  /** Too many cues for Rekordbox: the person has to choose which to remove. */
  overLimit: boolean
}

type QuestionOfKind = Pick<DudaQuestion, 'kind'> & Partial<DudaQuestion>
export type ProgressEntry = Pick<ReviewEntry,
  'status' | 'flags' | 'hasGrid' | 'eligible' | 'wouldWrite' | 'manualEdit' | 'audioMissing' | 'planMissing' | 'sectionsState' | 'writtenMatches' | 'autoRecalc'>

export function trackProgress(e: ProgressEntry, questions: ReadonlyArray<QuestionOfKind>): Progress {
  const has = (kind: DudaQuestion['kind']) => questions.some((q) => q.kind === kind)
  const flagged = (code: string) => e.flags.some((f) => f.code === code)
  const live = e.status === 'vigente' || e.status === 'bloqueado'
  const stale = e.status === 'desactualizado'
  const count = live ? buildQueue(questions as DudaQuestion[]).length : 0
  const overLimit = e.status === 'vigente' && flagged('OVER_LIMIT')
  const secciones = e.sectionsState === 'completas'
  const written = e.status === 'vigente' ? e.wouldWrite === false : stale && e.writtenMatches === true
  const analizado = e.hasGrid && !e.planMissing && (live || stale)
  const done = { analizado, secciones, dudas: analizado && (live ? count === 0 && !overLimit : written), escrito: written }
  const at = (step: StepKind, group: Group = 'falta'): Progress => ({ step, group, done, questions: count, overLimit })

  if (e.status === 'no_importado_a_rekordbox') return at('importar')
  if (e.audioMissing) return at('error', 'error')
  switch (e.status) {
    case 'fallo': return at('error', 'error')
    case 'pendiente_de_reanalisis':
      if (!e.hasGrid) return at('analizar')
      // a new track opens straight on Secciones: marking needs the audio and the grid, not the plan being calculated
      if (!e.planMissing) return at('sin_analisis')
      return secciones ? at('preparando', 'preparando') : at('secciones')
    case 'desactualizado':
      if (e.manualEdit) return at('manual')
      // nothing of the old plan is asked or counted: it is recalculated (at once when opened; the new music on its own)
      if (secciones && e.writtenMatches) return at('completo', 'completos')
      if (!secciones) return at('secciones')
      return e.autoRecalc ? at('preparando', 'preparando') : at('abrir')
    case 'bloqueado': return at(has('grilla') ? 'grilla' : 'compas')
    case 'vigente': {
      if (e.manualEdit) return at('manual')
      if (flagged('NO_GRID')) return at('analizar')
      if (has('grilla')) return at('grilla')
      if (has('compas')) return at('compas')
      if (!secciones) return at('secciones')
      if (has('frase')) return at('frase')
      if (has('voz')) return at('voz')
      if (overLimit) return at('cues')
      if (e.wouldWrite === true) return e.eligible ? at('escribir', 'listos') : at('revisar')
      return at('completo', 'completos')
    }
    default: {
      const unclassified: never = e.status
      return unclassified
    }
  }
}

/** contentId -> that track's open questions. */
export type QuestionsByTrack = Record<string, DudaQuestion[]>

/** The questions of one track, keyed by contentId. */
export function questionsByTrack<Q extends Pick<DudaQuestion, 'contentId'>>(questions: ReadonlyArray<Q>): Record<string, Q[]> {
  const out: Record<string, Q[]> = {}
  for (const q of questions) (out[q.contentId] ??= []).push(q)
  return out
}

/** "Falta: secciones, 1 duda y escribir". Empty when nothing is missing from the person. */
export function missingText(p: Progress): string {
  const t = T.prepare.pasos
  switch (p.step) {
    case 'completo': case 'preparando': case 'error': case 'escribir': return ''
    case 'importar': return t.faltaImportar
    case 'analizar': return t.faltaGrilla
    case 'sin_analisis': return t.faltaAnalisis
    case 'abrir': return t.faltaPonerloAlDia
    case 'manual': return t.faltaMirarTuCambio
    case 'revisar': return t.faltaRevisarlo
    default: {
      const parts: string[] = []
      if (p.step === 'grilla') parts.push(t.grilla)
      if (!p.done.secciones) parts.push(t.secciones)
      const dudas = p.questions - (p.step === 'grilla' ? 1 : 0)
      if (dudas > 0) parts.push(t.dudas(dudas))
      if (p.overLimit) parts.push(t.quitarCues)
      if (!p.done.escrito || !p.done.secciones) parts.push(t.escribir) // marking the sections adds hot cues to write
      const last = parts.pop() ?? ''
      return t.falta(parts.length ? t.lista(parts.join(', '), last) : last)
    }
  }
}

/** The one button of a row: what the person does next. */
export function actionText(p: Progress): string {
  const t = T.prepare.pasos
  const dudas = p.questions - (p.step === 'grilla' ? 1 : 0)
  switch (p.step) {
    case 'importar': return t.importarEnRekordbox
    case 'analizar': return t.analizarEnRekordbox
    case 'grilla': return t.corregirLaGrilla
    case 'secciones': return t.marcarSecciones
    case 'compas': case 'frase': case 'voz': return t.contestarDudas(Math.max(1, dudas))
    case 'cues': return t.quitarCuesBoton
    case 'abrir': return t.ponerAlDia
    case 'manual': return t.verElCambio
    case 'escribir': return t.verListo
    default: return t.ver
  }
}

/** «Pendientes» as it is now, plus - each where it was - the rows that have finished since it was last on screen, so they can
 *  be seen leaving. A row that is gone for any other reason (a filter, taking the track out) is not brought back. */
export function withDeparted<R>(before: readonly R[], now: readonly R[], keyOf: (row: R) => string, finished: ReadonlySet<string>): R[] {
  const here = new Set(now.map(keyOf))
  const out = [...now]
  before.forEach((row, at) => { if (finished.has(keyOf(row)) && !here.has(keyOf(row))) out.splice(at, 0, row) })
  return out
}
