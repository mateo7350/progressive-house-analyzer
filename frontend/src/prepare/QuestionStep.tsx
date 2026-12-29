// ONE question of the step on screen: the question on top (the backend's own words), the waveform placed on its stretch,
// listening, and the answers with what each one does on this track. Answering goes on to what comes next; Ctrl+Z goes back.
//
// Keys: Space play/pause the stretch, R again; voice S / N / D (U = one by one); phrase 1 / 2 / D; compás 1-9 / G / D; grid G.
import { useEffect, useRef, useState, type ReactNode, type Ref } from 'react'
import { AnimatePresence, useIsPresent } from 'motion/react'
import * as m from 'motion/react-m'
import { colors, REKORDBOX_COLOR_HEX } from '../app/theme'
import { isScreenCovered } from '../app/coveredScreen'
import TrackPlayer, { type Stretch, type TrackPlayerHandle } from './TrackPlayer'
import type { DudasState } from './reviewState'
import type { QueueItem } from './questionQueue'
import { mmSs, type ReviewEntry, type ReviewPreview, type SectionTipo } from './reviewLogic'
import { Answer, Busy, card, faint, Headline, Kbd } from './ui'
import { Button } from '../app/ui/Button'
import { Pause, Play } from '../app/ui/icons'
import { T } from '../texts'

/** What says which question this is. The answered one slides out to the left while the next comes in; the one leaving is
 *  only a picture: it takes no room, nothing on it can be pressed and nothing reads it. */
function Asked({ ref, children }: { ref?: Ref<HTMLDivElement>; children: (here: boolean) => ReactNode }) {
  const here = useIsPresent()
  return (
    <m.div ref={ref} initial={{ opacity: 0, x: 28 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -22 }} aria-hidden={here ? undefined : true}
      style={{ display: 'flex', flexDirection: 'column', gap: 16, ...(here ? {} : { position: 'absolute', top: 0, left: 0, right: 0, pointerEvents: 'none' }) }}>
      {children(here)}
    </m.div>
  )
}

/** The colour words the backend uses (review_questions_v1._COLOR_ES). */
const COLOR_HEX: Record<string, string | undefined> = {
  rosa: REKORDBOX_COLOR_HEX.pink, rojo: REKORDBOX_COLOR_HEX.red, naranja: REKORDBOX_COLOR_HEX.orange, amarillo: REKORDBOX_COLOR_HEX.yellow,
  verde: REKORDBOX_COLOR_HEX.green, celeste: REKORDBOX_COLOR_HEX.aqua, azul: REKORDBOX_COLOR_HEX.blue, violeta: REKORDBOX_COLOR_HEX.purple,
}

/** The stretch a question is about: a voice stretch is its own span; a compás / phrase point gets a short window; the grid none. */
function stretchOf(item: QueueItem): Stretch | null {
  if (item.startSeconds === null || item.kind === 'grilla') return null
  const end = item.kind === 'voz' ? (item.endSeconds ?? item.startSeconds + 16) : item.startSeconds + 8
  return { start: item.startSeconds, end }
}

/** The letters of the keys that have no big answer of their own (not words: they are what is printed on the keyboard). */
const KEY = { split: 'U', fix: 'G', close: 'D' } as const

interface Props {
  entry: ReviewEntry
  preview: ReviewPreview | null
  item: QueueItem
  index: number
  total: number
  dudas: DudasState
  /** what is being saved is an undo */
  undoing: boolean
  onSplit: () => void
}

export default function QuestionStep({ entry, preview, item, index, total, dudas, undoing, onSplit }: Props) {
  const t = T.prepare.preparar
  const q = item.questions[0]!
  const player = useRef<TrackPlayerHandle>(null)
  const [playing, setPlaying] = useState(false)
  useEffect(() => { setPlaying(false) }, [item.id]) // the next question has a player of its own
  const busy = dudas.answering !== null
  const stretch = stretchOf(item)
  const canClose = (dudas.optionsByKind[item.kind] ?? []).includes('no_se_puede') && q.closeLabel !== null
  const dissent = item.kind === 'frase' ? q.dissent ?? null : null
  const canMove = dissent !== null && dissent.moveToSeconds !== null

  const answerVoz = (answer: 'si' | 'no') => {
    if (item.questions.length > 1) void dudas.answerVozGroup(item.questions, answer)
    else void dudas.answerVoz(q, answer)
  }
  const close = () => {
    if (!canClose) return
    if (item.kind === 'voz' && item.questions.length > 1) void dudas.answerVozGroup(item.questions, 'no_se_puede')
    else void dudas.answerUnknown(q)
  }
  const candidate = (i: number) => {
    const c = q.candidates?.[i]
    if (!c) return
    if (q.kind === 'compas') void dudas.answerCompas(q, { bar_residue: c.bar_residue as number })
    else void dudas.answerFrase(q, { phrase_residue: c.phrase_residue as number })
  }
  const move = () => { if (canMove) void dudas.moveMark(q, dissent.tipo as SectionTipo, dissent.moveToSeconds as number) }
  const fixGrid = () => { if (q.fixGridOption) void dudas.fixGrid(q) }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isScreenCovered()) return
      const el = e.target as HTMLElement | null
      if (el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable)) return
      if (e.ctrlKey || e.metaKey || e.altKey) return
      const k = e.key.toLowerCase()
      if (e.key === ' ') { if (el?.tagName === 'BUTTON') return; e.preventDefault(); player.current?.toggle(); return }
      if (k === 'r' && stretch) { player.current?.replay(); return }
      if (busy || e.repeat) return // a key held down answers one question, not the next ones too
      if (item.kind === 'voz') {
        if (k === 's') answerVoz('si')
        else if (k === 'n') answerVoz('no')
        else if (k === 'u' && item.questions.length > 1) onSplit()
        else if (k === 'd') close()
      } else if (item.kind === 'frase' && dissent) {
        if (k === '1') candidate(0)
        else if (k === '2') move()
      } else if (item.kind === 'grilla') {
        if (k === 'g') fixGrid()
      } else {
        if (e.key >= '1' && e.key <= '9') candidate(Number(e.key) - 1)
        else if (k === 'g' && item.kind === 'compas') fixGrid()
        else if (k === 'd') close()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const effect = (answer: 'si' | 'no' | 'no_se_puede') => {
    const e = q.effects?.[answer]
    if (!e) return { text: undefined, dot: undefined }
    const text = answer === 'no_se_puede' ? t.hoyLoDejaria(e.color) : e.cue ? t.ahiVaUnCue(e.color) : t.sigueElColor(e.color)
    return { text, dot: COLOR_HEX[e.color] }
  }
  const voiceAnswer = (answer: 'si' | 'no' | 'no_se_puede', label: string, key: string, onClick: () => void) => {
    const { text, dot } = effect(answer)
    return <Answer answer={answer} label={label} keyName={key} effect={text} dot={dot} busy={busy} onClick={onClick} />
  }

  // a grid that can be fixed by moving it gets the short version and the steps; the other two problems, the backend's own words
  const movable = item.kind === 'grilla' && q.gridKind === 'corregible' && q.calibratedMs !== undefined
  const headline = item.kind !== 'grilla' ? q.message : movable ? t.grillaTitulo : t.grillaRevisarTitulo
  const under = item.kind !== 'grilla' ? q.context : movable ? t.bomboCorrido(Math.round(Math.abs(q.calibratedMs!)), q.calibratedMs! < 0) : q.message

  return (
    <>
    <div data-question-card data-kind={item.kind} data-group={item.questions.length > 1 ? item.questions.length : undefined} style={card}>
      <div style={{ position: 'relative', overflow: 'hidden' }}>
        <AnimatePresence initial={false}>
          <Asked key={item.id}>
            {(here) => (
              <>
                {item.kind !== 'grilla' && total > 0 && <div data-question-progress={here ? '' : undefined} style={faint}>{t.duda(index + 1, total)}</div>}
                <Headline title={headline}>{under}</Headline>
              </>
            )}
          </Asked>
        </AnimatePresence>
      </div>
      {/* the waveform never moves: it is only replaced */}
      <TrackPlayer key={item.id} ref={player} entry={entry} preview={preview} stretch={stretch} onPlayingChange={setPlaying} />
      {stretch && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
          <Button kind="primary" data-listen onClick={() => player.current?.toggle()} style={{ minHeight: 52, fontSize: 17, padding: '0 24px' }}>
            {playing ? <Pause /> : <Play />}{playing ? t.frenar : t.escucharTramo(mmSs(stretch.start), mmSs(stretch.end))} <Kbd>{t.espacio}</Kbd>
          </Button>
          <span style={faint}>{t.frenaSolo}</span>
        </div>
      )}
      {item.questions.length > 1 && <div data-group-note style={faint}>{t.tramosSeguidos(item.questions.length)}</div>}

      <AnimatePresence initial={false}>
        <m.div key={item.id} initial={{ opacity: 0, x: 28 }} animate={{ opacity: 1, x: 0 }} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {item.kind === 'voz' && (
            <>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                {voiceAnswer('si', t.siHayVoz, 'S', () => answerVoz('si'))}
                {voiceAnswer('no', t.noHayVoz, 'N', () => answerVoz('no'))}
                {canClose && voiceAnswer('no_se_puede', t.queDecidaPha, 'D', close)}
              </div>
              {item.questions.length > 1 && <div><Button data-answer="split" disabled={busy} onClick={onSplit}>{t.unoPorUno} <Kbd>{KEY.split}</Kbd></Button></div>}
            </>
          )}

          {item.kind === 'frase' && dissent && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
              <Answer answer="candidate-0" label={t.estaBienAhi} keyName="1" effect={t.seQueda(dissent.section, mmSs(dissent.seconds))} busy={busy} onClick={() => candidate(0)} />
              {canMove && <Answer answer="move" label={t.moverlo(dissent.bars)} keyName="2" effect={t.pasaA(dissent.section, mmSs(dissent.moveToSeconds as number))} busy={busy} onClick={move} />}
            </div>
          )}

          {item.kind === 'grilla' && (
            <>
              {movable && (
                <ol data-grid-steps style={{ margin: 0, paddingLeft: 20, display: 'flex', flexDirection: 'column', gap: 4, fontSize: 14 }}>
                  <li>{t.grillaPaso1}</li>
                  <li>{q.proposedLabel ? t.grillaPaso2(q.proposedLabel) : t.grillaPaso2SinPosicion}</li>
                  <li>{t.grillaPaso3}</li>
                </ol>
              )}
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                {q.fixGridOption && <Answer answer="fix_grid" label={t.yaLaCorregi} keyName="G" effect={t.phaLaVuelveAMedir} busy={busy} onClick={fixGrid} />}
                <button type="button" data-answer="dejar_asi" disabled={busy} onClick={() => void dudas.leaveGrid(q)}
                  style={{ flex: '1 1 220px', textAlign: 'left', padding: '14px 16px', borderRadius: 10, border: `1px solid ${colors.buttonBorder}`, background: colors.raised, color: busy ? colors.textFaint : colors.text, fontFamily: 'inherit', cursor: busy ? 'default' : 'pointer', display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <span style={{ fontSize: 15, fontWeight: 800 }}>{t.dejarlaAsi}</span>
                  <span style={faint}>{t.cuesSobreLaGrilla}</span>
                </button>
              </div>
            </>
          )}

          {(item.kind === 'compas' || (item.kind === 'frase' && !dissent)) && (
            <>
              {item.kind === 'compas' && q.fixGridOption && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-start' }}>
                  <span style={faint}>{q.fixGridOption.explanation}</span>
                  <Button data-answer="fix_grid" disabled={busy} onClick={fixGrid}>{q.fixGridOption.label} <Kbd>{KEY.fix}</Kbd></Button>
                </div>
              )}
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                {(q.candidates ?? []).map((c, i) => <Answer key={i} answer={`candidate-${i}`} label={c.label} keyName={String(i + 1)} busy={busy} onClick={() => candidate(i)} />)}
              </div>
              {canClose && <div><Button data-answer="close" disabled={busy} onClick={close}>{q.closeLabel} <Kbd>{KEY.close}</Kbd></Button></div>}
            </>
          )}
        </m.div>
      </AnimatePresence>

      {busy && <Busy data-testid="dudas-busy">{undoing ? t.deshaciendoTuRespuesta : t.guardandoRespuesta}</Busy>}
    </div>
    {item.kind !== 'grilla' && <div style={faint}>{t.alContestar}</div>}
    </>
  )
}
