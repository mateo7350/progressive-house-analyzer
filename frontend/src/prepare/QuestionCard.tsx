// ONE question of the queue, with its buttons. The words of the question come from the backend (`message`, `closeLabel`); this file only lays them
// out. The highlight of the stretch on the waveform is drawn by ReviewDetail in NEUTRAL colours (pink means voice on that waveform, so it is
// never used to point at a compás/frase question).
import { useEffect } from 'react'
import { colors, buttonDisabled, buttonSmall } from '../app/theme'
import { QUEUE_KIND_LABEL, mmSs, type DudaQuestion, type QueueKind } from './reviewLogic'
import type { QueueItem } from './questionQueue'
import { T } from '../texts'

const smallBtn = buttonSmall
const kbd = { fontFamily: "'JetBrains Mono', ui-monospace, monospace", fontSize: 10, padding: '0 5px', marginLeft: 6, border: `1px solid ${colors.inputBorder}`, borderRadius: 4, color: colors.textDim } as const

export interface QuestionActions {
  answerVoz: (answer: 'si' | 'no') => void
  splitGroup: () => void
  answerCandidate: (index: number) => void
  fixGrid: () => void
  close: () => void
  conflict: (answer: 'mantener_borrado' | 'aceptar_nuevo') => void
  listened: () => void
  openSections: () => void
  openCues: () => void
  listen: () => void
  replay: () => void
}

/** What closing a question without choosing DOES, in plain words (the button itself carries the backend's `closeLabel`). */
const CLOSE_GLOSS: Partial<Record<QueueKind, string>> = {
  voz: T.prepare.questionCard.phaSeQuedaConLo,
  compas: T.prepare.questionCard.seUsaLaGrillaTal,
  frase: T.prepare.questionCard.lasFrasesQuedanComoLas,
}

function useQueueKeys(item: QueueItem | null, a: QuestionActions, enabled: boolean, hasClose: boolean): void {
  useEffect(() => {
    if (!enabled || !item) return
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return
      if (e.ctrlKey || e.metaKey || e.altKey) return
      const k = e.key.toLowerCase()
      if (e.key === ' ') { if (t && t.tagName === 'BUTTON') return; e.preventDefault(); a.listen(); return }
      if (k === 'r') { a.replay(); return }
      if (item.kind === 'voz') {
        if (k === 's') a.answerVoz('si')
        else if (k === 'n') a.answerVoz('no')
        else if (k === 'u' && item.questions.length > 1) a.splitGroup()
        else if (k === 'd' && hasClose) a.close()
      } else if (item.kind === 'compas' || item.kind === 'frase') {
        const cands = item.questions[0]?.candidates ?? []
        if (e.key >= '1' && e.key <= '9' && Number(e.key) <= cands.length) a.answerCandidate(Number(e.key) - 1)
        else if (k === 'g' && item.kind === 'compas') a.fixGrid()
        else if (k === 'm' && item.kind === 'frase') a.openSections()
        else if (k === 'd' && hasClose) a.close()
      } else if (item.kind === 'grilla') {
        if (k === 'g') a.fixGrid()
      } else if (item.kind === 'cue_conflict') {
        if (k === 'm') a.conflict('mantener_borrado')
        else if (k === 'a') a.conflict('aceptar_nuevo')
      } else if (item.kind === 'revisar') {
        if (k === 'l') a.listened()
      } else if (item.kind === 'over_limit') {
        if (k === 'c') a.openCues()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
}

export default function QuestionCard({ item, busy, closeAvailable, overLimitCount, actions, keysEnabled }: {
  item: QueueItem
  busy: boolean
  /** the backend lists "no_se_puede" for this kind (QUESTION_OPTIONS) */
  closeAvailable: boolean
  overLimitCount: number
  actions: QuestionActions
  keysEnabled: boolean
}) {
  const q: DudaQuestion | undefined = item.questions[0]
  const closeLabel = q?.closeLabel ?? null
  const hasClose = closeAvailable && closeLabel !== null
  useQueueKeys(item, actions, keysEnabled, hasClose)
  const group = item.questions.length > 1
  const btn = (extra: object = {}) => (busy ? { ...buttonDisabled, padding: '3px 8px', fontSize: 11 } : { ...smallBtn, ...extra })
  const hint = (key: string) => <span style={kbd}>{key}</span>
  const where = item.startSeconds !== null
    ? (item.endSeconds !== null && item.kind === 'voz' ? `${mmSs(item.startSeconds)} – ${mmSs(item.endSeconds)}` : mmSs(item.startSeconds)) + (q ? ` · ${q.barLabel}` : '')
    : null
  return (
    <div data-question-card data-kind={item.kind} data-group={group ? item.questions.length : undefined} style={{ border: item.kind === 'grilla' ? `1.5px dashed ${colors.accent}` : `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 14, background: item.kind === 'grilla' ? colors.accentWash : colors.card }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6, flexWrap: 'wrap' }}>
        <span style={{ ...smallBtn, cursor: 'default', background: colors.accentWash, color: colors.text, pointerEvents: 'none', ...(item.kind === 'grilla' ? { border: `1.5px dashed ${colors.accent}` } : {}) }}>{item.kind === 'grilla' ? '↗ ' : ''}{QUEUE_KIND_LABEL[item.kind]}</span>
        {item.kind === 'grilla' && <span data-grid-outside style={{ fontSize: 11.5, fontWeight: 700, color: colors.accent }}>{T.prepare.questionCard.seArreglaEnRekordbox}</span>}
        {where && <span style={{ fontSize: 11.5, color: colors.textDim }}>{where}</span>}
        {group && <span data-group-note style={{ fontSize: 11.5, color: colors.textDim }}>{T.prepare.questionCard.agrupaTramosSeguidos(item.questions.length)}</span>}
        {item.startSeconds !== null && (
          <span style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
            <button data-answer="listen" style={smallBtn} onClick={actions.listen}>{T.prepare.questionCard.escucharElTramo}{hint(T.prepare.questionCard.espacio)}</button>
            <button data-answer="replay" style={smallBtn} onClick={actions.replay}>{T.prepare.questionCard.repetir}{hint('R')}</button>
          </span>
        )}
      </div>

      {item.kind === 'over_limit' ? (
        <>
          <div style={{ fontSize: 14, fontWeight: 700, marginBottom: 4 }}>{T.prepare.questionCard.cualesCuesQueresQuitar}</div>
          <div style={{ fontSize: 12.5, color: colors.textDim, marginBottom: 10, lineHeight: 1.5 }}>
            {T.prepare.questionCard.esteTemaTieneCuesY(overLimitCount)}
          </div>
          <button data-answer="open_cues" style={smallBtn} onClick={actions.openCues}>{T.prepare.questionCard.elegirCuesAQuitar}{hint('C')}</button>
        </>
      ) : (
        <>
          <div data-question-text style={{ fontSize: 14, fontWeight: 700, marginBottom: 4, lineHeight: 1.4 }}>{q?.message}</div>
          {q?.context && <div style={{ fontSize: 12, color: colors.textFaint, marginBottom: 8, lineHeight: 1.5 }}>{q.context}</div>}
          {group && <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 8 }}>{T.prepare.questionCard.siContestasAcaValePara(item.questions.length)}</div>}

          {item.kind === 'voz' && (
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
              <button data-answer="si" disabled={busy} style={btn()} onClick={() => actions.answerVoz('si')}>{group ? T.prepare.questionCard.siHayVozLosTramos : T.prepare.questionCard.siHayVoz}{hint('S')}</button>
              <button data-answer="no" disabled={busy} style={btn()} onClick={() => actions.answerVoz('no')}>{group ? T.prepare.questionCard.noHayVozLosTramos : T.prepare.questionCard.noHayVoz}{hint('N')}</button>
              {group && <button data-answer="split" disabled={busy} style={btn()} onClick={actions.splitGroup}>{T.prepare.questionCard.unoPorUno}{hint('U')}</button>}
            </div>
          )}

          {item.kind === 'grilla' && q?.proposedLabel && (
            <div data-grid-proposed style={{ fontSize: 13, color: colors.textDim, marginBottom: 6 }}>{T.prepare.questionCard.grillaDondeMirar(q.proposedLabel)}</div>
          )}

          {(item.kind === 'compas' || item.kind === 'grilla') && q?.fixGridOption && (
            <div style={{ margin: '8px 0' }}>
              <div style={{ fontSize: 11.5, color: colors.textFaint, marginBottom: 6 }}>{q.fixGridOption.explanation}</div>
              <button data-answer="fix_grid" disabled={busy} style={btn()} onClick={actions.fixGrid}>{q.fixGridOption.label}{hint('G')}</button>
            </div>
          )}

          {(item.kind === 'compas' || item.kind === 'frase') && (
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
              {(q?.candidates ?? []).map((c, i) => (
                <button key={i} data-answer={`candidate-${i}`} disabled={busy} style={btn()} onClick={() => actions.answerCandidate(i)}>{c.label}{i < 9 && hint(String(i + 1))}</button>
              ))}
            </div>
          )}

          {item.kind === 'frase' && (
            <div style={{ marginTop: 8 }}>
              <button data-frase-sections disabled={busy} style={btn()} onClick={actions.openSections}>{T.prepare.questionCard.marcarLasSeccionesDeEste}{hint('M')}</button>
              <div data-frase-autoclose style={{ fontSize: 11.5, color: colors.textFaint, marginTop: 4 }}>{T.prepare.questionCard.siMarcasLas4Secciones}</div>
            </div>
          )}

          {item.kind === 'cue_conflict' && (
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
              <button data-answer="mantener_borrado" disabled={busy} title={T.prepare.questionCard.tuBorradoSeRespetaEl} style={btn()} onClick={() => actions.conflict('mantener_borrado')}>{T.prepare.questionCard.mantenerMiBorrado}{hint('M')}</button>
              <button data-answer="aceptar_nuevo" disabled={busy} title={T.prepare.questionCard.seDejaSinEfectoTu} style={btn()} onClick={() => actions.conflict('aceptar_nuevo')}>{T.prepare.questionCard.aceptarElCueNuevo}{hint('A')}</button>
            </div>
          )}

          {item.kind === 'revisar' && (
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
              <button data-answer="revisado" disabled={busy} style={btn()} onClick={actions.listened}>{T.prepare.questionCard.yaLoRevise}{hint('L')}</button>
            </div>
          )}

          {hasClose && (
            <div style={{ marginTop: 10 }}>
              <button data-answer="close" disabled={busy} style={btn()} onClick={actions.close}>{closeLabel}{hint('D')}</button>
              <div style={{ fontSize: 11.5, color: colors.textFaint, marginTop: 4 }}>{CLOSE_GLOSS[item.kind]}</div>
            </div>
          )}
        </>
      )}
      {busy && <div data-testid="dudas-busy" style={{ fontSize: 11.5, color: colors.textFaint, marginTop: 8 }}>{T.prepare.questionCard.guardandoYRecalculandoElTema}</div>}
    </div>
  )
}
