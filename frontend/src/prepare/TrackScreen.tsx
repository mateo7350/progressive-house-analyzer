// One track: where it stands (4 steps) and ONLY the step it is on. Everything else - removing a cue, what PHA decided on its
// own, changing the sections, taking the track out - lives in the "⋯" menu.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { MoreHorizontal } from 'lucide-react'
import { AnimatePresence } from 'motion/react'
import { colors } from '../app/theme'
import CuesPanel, { type PanelKind } from './CuesPanel'
import QuestionStep from './QuestionStep'
import SectionsStep from './SectionsStep'
import TrackPlayer from './TrackPlayer'
import RemoveTrackDialog from './RemoveTrackDialog'
import { Strip } from './WriteRow'
import { isNewCue, previewStrip, segments } from './writeScreenLogic'
import { buildQueue } from './questionQueue'
import { reviewApi } from './reviewApi'
import { holding, type DudasState, type RecalcState, type ReviewState, type Work } from './reviewState'
import type { Progress } from './steps'
import { mmSs, oldCuesStayWarning, replacedCuesWarning, splitArtistTitle, type PlaylistGroup, type ReviewEntry, type ReviewPreview, type DudaQuestion } from './reviewLogic'
import { Bar, Busy, card, dim, faint, Headline, Kbd, StepBar, StepIcon } from './ui'
import { Button } from '../app/ui/Button'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { CircleAlert, Trash2 } from 'lucide-react'
import { Menu, type MenuItem } from '../app/ui/Menu'

interface Props {
  entry: ReviewEntry
  progress: Progress
  /** This track's open questions. */
  questions: DudaQuestion[]
  review: ReviewState
  dudas: DudasState
  recalc: RecalcState
  /** "Track k de n" of the pending tracks; null when this one is not in that line. */
  position: { k: number; n: number } | null
  next: ReviewEntry | null
  readyCount: number
  /** Loop playlists this track is in (names), once known. */
  loopNames: string[] | null
  onBack: () => void
  onNext: () => void
  onReady: () => void
}

function Message({ title, children, extra }: { title: string; children?: ReactNode; extra?: ReactNode }) {
  return <div style={card}><Headline title={title}>{children}</Headline>{extra}</div>
}

/** The step is being replaced by what was just saved: said as loudly as «poniendo al día», with nothing left to press twice. */
function Working({ work, error, onRetry, onNext }: { work: Work; error: string | null; onRetry: () => void; onNext: (() => void) | null }) {
  const t = T.prepare.preparar
  const title = work.what === 'secciones' ? (work.saved ? t.seccionesGuardadas : t.guardandoSecciones)
    : work.what === 'deshacer' ? (work.saved ? t.respuestaDeshecha : t.deshaciendoTuRespuesta)
      : work.saved ? t.respuestaGuardada : t.guardandoTuRespuesta
  const failed = work.saved ? error : null
  return (
    <div style={card} data-working={work.what} data-saved={work.saved}>
      <Headline title={title}>{failed ? t.guardadoSinReleer(failed) : t.calculandoLasDudas}</Headline>
      {failed ? <div><Button data-working-retry onClick={onRetry}>{t.reintentar}</Button></div> : <Bar />}
      {/* not before the server has it: leaving then would lose the word on a failed save */}
      {work.saved && onNext && <div><Button data-next-track onClick={onNext}>{t.pasarAlSiguiente}</Button></div>}
    </div>
  )
}

/** The way out for a track stopped because something of PHA's was changed by hand in Rekordbox. */
function TakeHotCue({ entry, review }: { entry: ReviewEntry; review: ReviewState }) {
  const [busy, setBusy] = useState(false)
  const [said, setSaid] = useState<string | null>(null)
  const take = async () => {
    if (!entry.contentId) return
    setBusy(true)
    const contentId = entry.contentId
    const res = await holding(review.holdList(contentId, 'cambio'), () => reviewApi.takeHotCue(contentId))
    if (!res.ok) setBusy(false) // done: the button stays off until the list shows the track without it
    setSaid(res.ok ? (res.data.message ?? T.prepare.reviewSection.listo) : res.message)
    if (res.ok) void review.refresh()
  }
  if (!entry.takeableHotCues && !said) return null
  return (
    <div>
      {!!entry.takeableHotCues && <Button data-take-hotcue disabled={busy} onClick={() => void take()}>{busy ? T.prepare.reviewSection.recalculando : T.prepare.reviewSection.tomarMiCambioComoLa}</Button>}
      {said && <div data-take-hotcue-result style={{ ...faint, marginTop: 6 }}>{said}</div>}
    </div>
  )
}

/** The real stages of a calculation, in the order they run (scripts/product/plan_stages_v1.py). */
const STAGES = ['leer', 'colores', 'grilla', 'cues']

/** Sections saved while PHA was still calculating: nothing to wait for. Says when it finishes and what was left to answer. */
function SectionsSaved({ calculating, stages, doubts, failure, next, onNext, onBack, onAnswer, onRetry }: {
  calculating: boolean
  stages: Array<{ stage: string; seconds: number; running: boolean }>
  doubts: number
  failure: string | undefined
  next: ReviewEntry | null
  onNext: () => void
  onBack: () => void
  onAnswer: () => void
  onRetry: () => void
}) {
  const t = T.prepare.preparar
  return (
    <div style={card} data-sections-saved data-calculating={calculating}>
      <Headline title={t.seguiConOtro}>{calculating ? t.terminaSolo : doubts ? t.dudasTeEsperan : t.terminado}</Headline>
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
        {next && <Button kind="primary" data-next-track onClick={onNext}>{t.siguienteTrack(splitArtistTitle(next.name).title)}</Button>}
        <Button data-back-to-list onClick={onBack}>{t.volverAPreparar}</Button>
      </div>
      <div style={{ borderTop: `1px solid ${colors.divider}`, paddingTop: 14, display: 'flex', flexDirection: 'column', gap: 12 }}>
        {failure !== undefined ? (
          <div data-recalc-failed style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 13 }}>
            <CircleAlert size={15} aria-hidden />
            <span>{t.preparandoFallo(failure)}</span>
            <Button data-recalc-retry onClick={onRetry}>{t.reintentar}</Button>
          </div>
        ) : calculating ? STAGES.map((name) => {
          const s = stages.find((x) => x.stage === name)
          return (
            <div key={name} data-stage={name} data-state={!s ? 'pending' : s.running ? 'running' : 'done'} style={{ display: 'flex', alignItems: 'center', gap: 12, fontSize: 14, fontWeight: s?.running ? 800 : 600, color: s ? colors.text : colors.textFaint }}>
              <StepIcon done={!!s && !s.running} now={!!s?.running} />{t.etapas[name]}
              {s?.running && <span style={faint}>{t.segundos(Math.round(s.seconds))}</span>}
            </div>
          )
        }) : (
          <div data-calculated style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', fontSize: 14, fontWeight: 700 }}>
            <span style={{ display: 'flex', alignItems: 'center', gap: 12 }}><StepIcon done now={false} />{t.termino(doubts)}</span>
            {doubts > 0 && <Button data-answer-now onClick={onAnswer}>{t.contestarlasAhora(doubts)}</Button>}
          </div>
        )}
      </div>
    </div>
  )
}

export default function TrackScreen({ entry, progress, questions, review, dudas, recalc, position, next, readyCount, loopNames, onBack, onNext, onReady }: Props) {
  const t = T.prepare.preparar
  const preview = review.previews[entry.key] ?? null
  const previewError = review.previewErrors[entry.key] ?? null
  const [panel, setPanel] = useState<PanelKind | null>(null)
  const [removing, setRemoving] = useState(false)
  const [editSections, setEditSections] = useState(false)
  const [splitGroups, setSplitGroups] = useState<ReadonlySet<string>>(new Set())
  const { loadPreview } = review
  const { request } = recalc
  const writtenWhen = useWrittenWhen(entry.contentId, progress.step === 'completo')

  // the preview follows the track: whatever recalculates it changes its status, decision or state hash
  useEffect(() => {
    if (!entry.inRekordbox) return
    void loadPreview(entry.key)
  }, [entry.key, entry.inRekordbox, entry.status, entry.stateHash, entry.decision.decided_at, loadPreview])

  // an out-of-date (or missing) plan is brought up to date as soon as the track is opened: this one goes first
  const waiting = !!entry.planMissing || (entry.status === 'desactualizado' && !entry.manualEdit)
  useEffect(() => {
    if (waiting && entry.contentId) void request(entry.contentId)
  }, [waiting, entry.contentId, request])
  // the next track's waveform is read while the person is on this one
  useEffect(() => {
    if (next?.inRekordbox && !next.audioMissing) void reviewApi.waveform3Band(next.key)
  }, [next?.key, next?.inRekordbox, next?.audioMissing])
  const failure = entry.contentId ? recalc.failed[entry.contentId] : undefined
  // the real stages of this track's calculation: how much of it is done, or that it waits for its turn
  const stages = (entry.contentId ? recalc.stages[entry.contentId] : undefined) ?? []
  const calculating = !waiting || failure !== undefined ? null
    : entry.contentId && recalc.running.includes(entry.contentId) ? (100 / STAGES.length) * stages.filter((s) => !s.running).length : 'turno' as const

  const step = progress.step
  // sections saved while it was still calculating: the person goes on with another track
  const [savedHere, setSavedHere] = useState(false)
  // marks being taken are never interrupted: a calculation that finds the grid shifted says so after they are saved
  const marking = useRef(false)
  const interrupted = marking.current && entry.sectionsState !== 'completas' && (step === 'grilla' || step === 'compas')
  const items = useMemo(() => {
    if (step !== 'grilla' && step !== 'compas' && step !== 'frase' && step !== 'voz') return []
    const mine = questions.filter((q) => q.kind === step)
    return step === 'voz' ? buildQueue(mine, splitGroups) : buildQueue(mine)
  }, [questions, step, splitGroups])
  // "Duda 2 de 5": answering takes a card away, so the position is counted from how many there were
  const total = useRef(0)
  total.current = Math.max(total.current, items.length)
  // the bar of «Dudas» moves with every question answered, whatever its kind; a sliver stands for «you are here»
  const open = questions.filter((q) => q.kind === 'compas' || q.kind === 'frase' || q.kind === 'voz').length
  const asked = useRef(0)
  asked.current = Math.max(asked.current, open)
  const stepFill = step === 'compas' || step === 'frase' || step === 'voz' ? 0.1 + 0.9 * (asked.current ? 1 - open / asked.current : 0)
    : step === 'escribir' ? 0.1 : 1

  // the cues as they were while the last question was on screen: one that its answer adds grows into the strip
  const cues = useMemo(() => previewStrip(preview?.after ?? []), [preview?.after])
  const before = useRef<typeof cues | null>(null)
  if (preview && !waiting && items.length > 0 && cues.length > 0) before.current = cues
  const player = !entry.audioMissing && <TrackPlayer entry={entry} preview={preview} overview listen={{ label: t.escuchar }} />
  const padNotes = (preview?.padNotes ?? entry.padNotes ?? []).map((n) => <Notice kind="warn" key={n} data-pad-note style={{ fontSize: 12, fontWeight: 600, lineHeight: 1.5 }}>{n}</Notice>)
  const notice = entry.contentId ? dudas.notices[entry.contentId] : undefined
  const canUndo = !!entry.contentId && dudas.undoStack[dudas.undoStack.length - 1] === entry.contentId
  const undo = canUndo && (
    <Button data-undo disabled={!!dudas.answering} onClick={() => void dudas.undoLast()}>{t.deshacer} <Kbd>{t.ctrlZ}</Kbd></Button>
  )
  const work = entry.contentId ? review.work[entry.contentId] : undefined
  // Sections: the step is over when the list says so. An answer: the question card says it while there is one; with none left
  // and the list not read yet, a question step would be empty.
  const working = !!work && (work.what === 'secciones' || (items.length === 0 && (step === 'grilla' || step === 'compas' || step === 'frase' || step === 'voz')))
  // whatever else is on screen is a little behind what was just saved
  const updating = !!work && !working && items.length === 0
  const loadingTrack = entry.inRekordbox && !entry.audioMissing && !preview && !previewError && !waiting && step !== 'secciones'
  const workingCard = work && <Working work={work} error={review.error} onRetry={() => void review.refresh()} onNext={next ? onNext : null} />
  const nextButton = next && <Button kind="primary" data-next-track onClick={onNext}>{t.siguienteTrack(splitArtistTitle(next.name).title)}</Button>

  const blocker = entry.flags.find((f) => f.severity === 'blocker')?.reason_es
  const marked = preview?.sections?.slots.filter((s) => s.status === 'marcado' && s.ms !== null) ?? []
  const sectionsLine = entry.sectionsState === 'completas' ? t.cuesYSecciones(entry.proposedCues, entry.sectionCount ?? 0) : null

  let body: ReactNode
  if (savedHere && step !== 'error') {
    body = <SectionsSaved calculating={waiting} stages={stages} doubts={buildQueue(questions).length} failure={failure} next={next}
      onNext={onNext} onBack={onBack} onAnswer={() => setSavedHere(false)} onRetry={() => entry.contentId && void request(entry.contentId)} />
  } else if (step === 'error') {
    body = <Message title={t.errorTitulo} extra={entry.audioMissing ? null : player}>{entry.audioMissing ? t.faltaElAudio(entry.path) : blocker ?? t.fallaAlCalcular}</Message>
  } else if (step === 'importar') {
    body = <Message title={t.importarTitulo} extra={player}>{t.importarTexto}</Message>
  } else if (step === 'analizar') {
    body = <Message title={t.sinGrillaTitulo} extra={player}>{t.sinGrillaTexto}</Message>
  } else if (step === 'sin_analisis') {
    body = <Message title={t.sinAnalisisTitulo} extra={player}>{t.sinAnalisisTexto}</Message>
  } else if (step === 'manual') {
    body = <Message title={t.manualTitulo} extra={<>{padNotes}<TakeHotCue entry={entry} review={review} />{player}</>}>{entry.eligibilityReason ?? t.manualTexto}</Message>
  } else if (waiting && step !== 'secciones' && work?.what !== 'secciones' && !interrupted) {
    // only a track that is already marked waits here
    body = (
      <div style={card} data-preparing>
        <Headline title={t.preparandoTitulo}>{t.preparandoTexto}</Headline>
        {/* no value: PHA cannot know how far it is, so the bar only says it is working */}
        {failure === undefined && <Bar data-preparing-bar />}
        {failure !== undefined && (
          <div data-recalc-failed style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 13 }}>
            <CircleAlert size={15} aria-hidden />
            <span>{t.preparandoFallo(failure)}</span>
            <Button data-recalc-retry onClick={() => entry.contentId && void request(entry.contentId)}>{t.reintentar}</Button>
          </div>
        )}
        {/* the old plan's cues are not shown: only the track */}
        {!entry.audioMissing && <TrackPlayer entry={entry} preview={preview && { ...preview, after: [] }} listen={{ label: t.escucharMientras, primary: true }}
          beside={next && <Button data-next-track onClick={onNext}>{t.pasarAlSiguiente}</Button>} />}
      </div>
    )
  } else if (editSections || step === 'secciones' || work?.what === 'secciones' || interrupted) {
    marking.current = true
    body = (
      <>
        {waiting && failure !== undefined && (
          <Notice kind="error" data-recalc-failed style={{ fontSize: 13 }}>
            {t.preparandoFallo(failure)} <Button data-recalc-retry onClick={() => entry.contentId && void request(entry.contentId)}>{t.reintentar}</Button>
          </Notice>
        )}
        {working && workingCard}
        {/* kept (with its marks) while it is saved, in case that fails; hidden without losing its width, which the waveform
            is measured by */}
        <div style={working ? { height: 0, overflow: 'hidden', visibility: 'hidden' } : undefined}>
          <SectionsStep entry={entry} preview={preview} holdList={review.holdList} locked={!!work} calculating={waiting && failure === undefined} onSaved={(unchanged) => {
            setEditSections(false)
            marking.current = false
            if (unchanged) return
            if (waiting && entry.contentId) {
              setSavedHere(true)
              void request(entry.contentId, true) // the plan reads the marks: calculated again if it was already under way
            }
            void review.refresh()
            void dudas.refresh()
            void loadPreview(entry.key)
          }} />
        </div>
      </>
    )
  } else if (working) {
    body = workingCard
  } else if (items.length > 0) {
    body = (
      <QuestionStep entry={entry} preview={preview} item={items[0]!} dudas={dudas}
        index={total.current - items.length} total={total.current} undoing={work?.what === 'deshacer'}
        onSplit={() => setSplitGroups((s) => new Set([...s, items[0]!.id]))} />
    )
  } else if (step === 'grilla' || step === 'compas' || step === 'frase' || step === 'voz') {
    body = <Message title={dudas.error ? t.errorTitulo : t.cargando}>{dudas.error ? t.noSePudieronLeerDudas(dudas.error) : null}</Message>
  } else if (step === 'cues') {
    body = (
      <Message title={t.demasiadosCues(entry.proposedCues)} extra={<><div><Button kind="primary" data-choose-cues onClick={() => setPanel('cues')}>{t.elegirCues}</Button></div>{player}</>} />
    )
  } else if (step === 'revisar' || step === 'abrir') {
    body = <Message title={t.revisarTitulo} extra={player}>{entry.eligibilityReason ?? blocker}</Message>
  } else if (step === 'escribir') {
    body = (
      <div style={card} data-ready>
        <Headline title={t.listoTitulo}>{t.listoTexto}</Headline>
        {/* the colours instead of the waveform */}
        {cues.length > 0 && (
          <div data-ready-strip style={{ display: 'flex', padding: '0 3px' }}>
            <Strip height={24} pieces={segments(cues, preview?.grid.at(-1)?.[0] ?? 0)} isNew={(i) => !!before.current && isNewCue(cues[i]!, before.current)} />
          </div>
        )}
        <div style={dim}>{t.asiVaAQuedar(entry.proposedCues, entry.sectionCount ?? 0)}</div>
        {entry.writeReason && <div data-write-reason style={dim}>{entry.writeReason}</div>}
        {replacedCuesWarning(preview?.manualCues ?? entry.manualCues) && <Notice kind="warn" style={{ fontSize: 12, fontWeight: 600 }}>{replacedCuesWarning(preview?.manualCues ?? entry.manualCues)}</Notice>}
        {oldCuesStayWarning(preview) && <Notice kind="warn" style={{ fontSize: 12, fontWeight: 600 }}>{oldCuesStayWarning(preview)}</Notice>}
        {padNotes}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {nextButton}
          <Button kind={next ? 'secondary' : 'primary'} data-see-ready onClick={onReady}>{t.verLosListos(readyCount)}</Button>
          {undo}
          {!entry.audioMissing && <TrackPlayer entry={entry} preview={preview} waveless listen={{ label: t.escuchar }} />}
        </div>
      </div>
    )
  } else {
    const rows: Array<[string, string]> = [
      // a section is named by where the transition arrives ("Intro → Build Up" is the Build Up); the Intro has no mark
      [t.dtSecciones, marked.length ? [t.intro, ...marked.map((s) => `${s.label.split('→').pop()!.trim()} ${mmSs(s.ms! / 1000)}`)].join(' · ') : t.noTiene],
      [t.dtDudas, t.ningunaPendiente],
      [t.dtRekordbox, [sectionsLine, writtenWhen && t.escritoEl(writtenWhen)].filter(Boolean).join(', ')],
      // the loop playlists have their own line below
      [t.dtPlaylist, (entry.groups ?? []).filter((g) => g !== 'none').map((g) => playlistName(review.groups, g)).filter((x) => x && !x.startsWith(t.dtLoops)).join(', ') || t.sinPlaylist],
      [t.dtLoops, loopNames === null ? t.cargando : loopNames.join(', ') || t.sinPlaylistDeLoops],
    ]
    body = (
      <div style={card} data-complete>
        <Headline title={t.completoTitulo}>{t.completoTexto}</Headline>
        {player}
        <dl style={{ margin: 0, fontSize: 14 }}>
          {rows.map(([dt, dd], i) => (
            <div key={dt} style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 20px', padding: '12px 0', borderTop: i ? `1px solid ${colors.divider}` : undefined }}>
              <dt style={{ flex: '0 0 130px', color: colors.textFaint }}>{dt}</dt>
              <dd data-summary={dt} style={{ margin: 0, flex: '1 1 300px', fontWeight: 600 }}>{dd}</dd>
            </div>
          ))}
        </dl>
        {padNotes}
        <div>
          <Button data-back-bottom onClick={onBack}>{t.volverAPreparar}</Button>
        </div>
      </div>
    )
  }

  const menuItems: MenuItem[] = [
    ...(!waiting && !working && (preview?.after.length ?? 0) > 0 ? [{ id: 'cue', label: t.menuQuitarCue, onSelect: () => setPanel('cues') }] : []),
    ...(preview && !waiting ? [{ id: 'decidido', label: t.menuQueDecidio, onSelect: () => setPanel('decidido') }] : []),
    ...(!waiting && !working && step !== 'secciones' && entry.status === 'vigente' ? [{ id: 'secciones', label: t.menuSecciones, onSelect: () => setEditSections(true) }] : []),
    ...(editSections ? [{ id: 'volver-paso', label: t.cerrar, onSelect: () => setEditSections(false) }] : []),
    { id: 'sacar', label: t.menuSacar, icon: Trash2, onSelect: () => setRemoving(true) },
  ]

  return (
    <div data-track-screen data-step-kind={step} style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 1040, width: '100%', margin: '0 auto' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px 18px', flexWrap: 'wrap' }}>
        <Button data-back style={{ border: 'none', padding: 0, color: colors.textDim }} onClick={onBack}>{t.volver}</Button>
        <h1 data-track-name style={{ flex: '1 1 360px', margin: 0, fontSize: 22, fontWeight: 800, letterSpacing: '-0.01em' }}>{entry.name}</h1>
        {position && <span data-track-position style={faint}>{t.trackDe(position.k, position.n)}</span>}
        <Menu data-more label={t.masOpciones} style={{ padding: '0 10px' }} trigger={<MoreHorizontal size={18} />} items={menuItems} />
      </div>

      {/* while the plan is brought up to date the step under way is the first one */}
      <StepBar progress={savedHere && waiting ? { ...progress, step: 'completo', done: { ...progress.done, analizado: false, secciones: true, dudas: false, escrito: false } }
        : work?.what === 'secciones' && work.saved && !waiting ? { ...progress, step: 'voz', done: { ...progress.done, secciones: true, dudas: false } } : progress}
        fill={work?.what === 'secciones' && work.saved ? 0.1 : stepFill} calculating={step === 'manual' || step === 'error' ? null : calculating} />
      {notice && (
        <div data-testid="dudas-result" role="status" style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 13, color: colors.textDim, background: colors.selected, borderRadius: 8, padding: '8px 12px' }}>
          <span>{notice}</span>
          {step !== 'escribir' && undo}
        </div>
      )}
      {dudas.answerError && <Notice kind="error" data-answer-error role="alert" style={{ fontSize: 13, background: colors.selected, borderRadius: 8, padding: '8px 12px' }}>{t.noSePudoGuardar(dudas.answerError)}</Notice>}
      {previewError && !preview && <Notice kind="error" role="alert" style={{ fontSize: 13, background: colors.selected, borderRadius: 8, padding: '8px 12px' }}>{T.prepare.reviewSection.noSePudoCargarEl(previewError)}</Notice>}
      {review.notice && <div data-review-notice role="status" style={faint}>{review.notice}</div>}
      {updating && work && (
        <Busy data-updating>
          {work.saved ? (review.error ? t.guardadoSinReleer(review.error) : t.actualizandoEsteTrack) : work.what === 'deshacer' ? t.deshaciendoTuRespuesta : t.guardandoElCambio}
        </Busy>
      )}
      {loadingTrack && <Busy data-loading-track>{t.cargandoElTrack}</Busy>}

      {body}

      <AnimatePresence>{panel && <CuesPanel key="panel" kind={panel} entry={entry} preview={preview as ReviewPreview | null} review={review} onClose={() => setPanel(null)} />}</AnimatePresence>
      <AnimatePresence>{removing && <RemoveTrackDialog key="remove" selection={[{ id: entry.key, key: entry.key, path: entry.path, label: entry.name }]} onClose={() => setRemoving(false)} onDone={review.removeEntries} />}</AnimatePresence>
    </div>
  )
}

/** "hoy a las 15:40" for a track that is in the last write; only that one is dated. */
function useWrittenWhen(contentId: string | null, wanted: boolean): string | null {
  const [when, setWhen] = useState<string | null>(null)
  useEffect(() => {
    if (!wanted || !contentId) return
    let alive = true
    void reviewApi.lastWrite().then((res) => {
      const last = res.ok ? res.data.lastWrite : null
      if (!alive || !last?.tracks.some((x) => x.contentId === contentId)) return
      const at = new Date(last.writtenAt)
      const hour = at.toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit', hour12: false })
      setWhen(at.toDateString() === new Date().toDateString() ? T.prepare.preparar.hoyALas(hour) : T.prepare.preparar.elDiaALas(at.toLocaleDateString('es-AR'), hour))
    })
    return () => { alive = false }
  }, [contentId, wanted])
  return when
}

function playlistName(groups: PlaylistGroup[], id: string): string {
  const g = groups.find((x) => x.id === id)
  return g ? g.label || g.name : ''
}
