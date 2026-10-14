// "Vocales" - one doubt question at a time: does this quadrature actually contain vocals? Every answer is saved
// server-side (data/vocal_answers) and wins over the automatic rule; "no sé" or leaving it unanswered keeps the
// automatic result. Never writes to Rekordbox by itself - a track whose cues change from an answer falls back into
// "Para revisar" (VOCAL_ANSWER_CHANGED), where the user must look at the preview and approve it again.
//
// VocalTab (below) is the "Vocales" tab of a single track's ReviewDetail - scoped to just that track's own
// questions. useVocalState/VocalState are shared with ReviewSection.tsx: PrepareView creates ONE instance, used
// both for this tab and for the "Preguntas de voz sin responder (N)" chip count on each row of the track list.
//
// Answering/undoing never re-fetches the whole question list (that spawns Python and can take seconds, and a
// second click during that wait could land on stale data): the result is applied to local state immediately, and
// only a playlist change re-fetches everything. See vocalLogic.applyLocalAnswer/adjustGroupPending.
//
// Every audio player in this section shares one AudioExclusivityContext so starting one always pauses any other -
// never two clips playing at once.
import { useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { HelpCircle, LoaderCircle, RotateCcw, Volume2 } from 'lucide-react'
import { colors, buttonPrimary, buttonDisabled, buttonSecondary, buttonSmall } from '../app/theme'
import { reviewApi } from './reviewApi'
import ScrubbablePlayer, { type ScrubbablePlayerHandle } from './ScrubbablePlayer'
import { questionContentId, type PlaylistGroup, type ReviewEntry } from './reviewLogic'
import type { ReviewState } from './ReviewSection'
import { AudioExclusivityContext } from './audioExclusivity'
import { SkeletonRows } from '../app/LoadingSkeleton'
import {
  ANSWER_LABEL, CHART_CAPTION, CLIP_CONTEXT_PAD_SECONDS, EXTENDED_CLIP_CONTEXT_PAD_SECONDS, HELP_TEXT_BY_KIND, KIND_LABEL, QUESTION_KINDS, QUESTION_TEXT,
  absoluteMsInClip, adjacentPendingIndex, adjustGroupPending,
  answerStatusLabel, applyLocalAnswer, chartModel, clipDurationForPad, clipUrl, kindOf, questionFactsLine,
  firstVocalHitOffsetSeconds, jumpTargetInClip, isPending, nextPendingIndex,
  progressOf, progressText, removeTrackQuestions, withLocalAnswer,
  type QuestionKind, type VocalQuestion, type VocalResponse,
} from './vocalLogic'

const smallBtn = buttonSmall

/** `kind` (2026-10-02, "Preguntas"): AppShell creates one instance per bit - 'vocal' (the original, unchanged: same
 * list endpoint, same requests), 'melody' and 'rhythm' (question-list + the same answer routes with `kind`). */
export function useVocalState(kind: QuestionKind = 'vocal') {
  const [questions, setQuestions] = useState<VocalQuestion[]>([])
  const [groups, setGroups] = useState<PlaylistGroup[]>([])
  const [playlistsAvailable, setPlaylistsAvailable] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  // GLOBAL across every track (this hook has exactly one instance, created once by PrepareView - see this file's
  // header comment) - "Guardar respuesta" in VocalTab only ever stages here, keyed by question.id, never sends
  // anything. Lives here specifically so it survives navigating to a different track's own Vocales tab (a fresh
  // VocalTab instance), which is the whole point: answer several tracks' worth of doubts, then Aplicar once for
  // everything. See applyStaged() below for the actual bulk send, and ReviewSection.tsx's toolbar for the button.
  const [staged, setStaged] = useState<Map<string, VocalResponse>>(new Map())
  /** Where a staged id goes when it is not a question of the list (see stageQuadrature). */
  const [stagedTargets, setStagedTargets] = useState<Map<string, { contentId: string; quadrature: number }>>(new Map())
  // 2026-10-12: ids the user picked ANY colour for this session, even one that left the bit at the automatic
  // guess (so nothing landed in `staged` for it - see editModeLogic.colorPickSteps). Survives applyStaged() (unlike
  // staged/stagedTargets, which are consumed by it) - a confirmed-but-unchanged id has nothing to send, so nothing
  // about it ever becomes true server-side; this is the only record that the user already reviewed it. Reset only
  // when its track's questions are removed entirely (removeTrack below).
  const [confirmed, setConfirmed] = useState<Set<string>>(new Set())
  const [applying, setApplying] = useState(false)
  const [applyProgress, setApplyProgress] = useState<{ done: number; total: number } | null>(null)

  const refresh = useCallback(async (playlist?: string) => {
    setLoading(true)
    setError(null)
    const res = kind === 'vocal' ? await reviewApi.vocalList(playlist) : await reviewApi.questionList(kind, playlist)
    if (res.ok) {
      setQuestions(res.data.questions)
      setGroups(res.data.groups)
      setPlaylistsAvailable(res.data.playlistsAvailable)
    } else setError(res.message)
    setLoading(false)
  }, [kind])

  // Every mutation below: ONE network call, then an OPTIMISTIC local update - never a full list refresh.
  const answer = useCallback(async (q: VocalQuestion, respuesta: VocalResponse): Promise<string | null> => {
    setSaving(true)
    setNotice(null)
    const res = await reviewApi.vocalAnswer(q.contentId, q.quadrature, respuesta, kind)
    setSaving(false)
    if (!res.ok) {
      setNotice(res.message)
      return null
    }
    const wasPending = isPending(q)
    setQuestions((qs) => applyLocalAnswer(qs, q.contentId, [q.quadrature], respuesta, new Date().toISOString()))
    if (wasPending) setGroups((gs) => adjustGroupPending(gs, q.groups, -1))
    return res.data.message
  }, [kind])

  const undo = useCallback(async (q: VocalQuestion): Promise<string | null> => {
    setSaving(true)
    setNotice(null)
    const res = await reviewApi.vocalUndo(q.contentId, q.quadrature, kind)
    setSaving(false)
    if (!res.ok) {
      setNotice(res.message)
      return null
    }
    const wasPending = isPending(q)
    setQuestions((qs) => applyLocalAnswer(qs, q.contentId, [q.quadrature], null, null))
    if (!wasPending) setGroups((gs) => adjustGroupPending(gs, q.groups, 1))
    return res.data.message
  }, [kind])

  const batchAnswer = useCallback(async (contentId: string, quadratures: number[], respuesta: VocalResponse, groupIds: string[]): Promise<string | null> => {
    setSaving(true)
    setNotice(null)
    const res = await reviewApi.vocalBatchAnswer(contentId, quadratures, respuesta, kind)
    setSaving(false)
    if (!res.ok) {
      setNotice(res.message)
      return null
    }
    setQuestions((qs) => applyLocalAnswer(qs, contentId, quadratures, respuesta, new Date().toISOString()))
    setGroups((gs) => adjustGroupPending(gs, groupIds, -quadratures.length))
    return res.data.message
  }, [kind])

  const batchUndo = useCallback(async (contentId: string, quadratures: number[], groupIds: string[]): Promise<string | null> => {
    setSaving(true)
    setNotice(null)
    const res = await reviewApi.vocalBatchUndo(contentId, quadratures, kind)
    setSaving(false)
    if (!res.ok) {
      setNotice(res.message)
      return null
    }
    setQuestions((qs) => applyLocalAnswer(qs, contentId, quadratures, null, null))
    setGroups((gs) => adjustGroupPending(gs, groupIds, quadratures.length))
    return res.data.message
  }, [kind])

  useEffect(() => {
    void refresh()
  }, [refresh])

  // "Eliminar track": the track (and every quadratura's doubt with it) is already gone from Rekordbox by the
  // time this runs - drop all its questions locally, no refresh().
  const removeTrack = useCallback((contentId: string) => {
    const groupIds = new Set<string>()
    let pendingRemoved = 0
    for (const q of questions) {
      if (q.contentId !== contentId) continue
      if (isPending(q)) pendingRemoved += 1
      for (const g of q.groups) groupIds.add(g)
    }
    setQuestions((qs) => removeTrackQuestions(qs, contentId))
    if (pendingRemoved > 0) setGroups((gs) => adjustGroupPending(gs, [...groupIds], -pendingRemoved))
    setStaged((prev) => {
      const next = new Map(prev)
      for (const q of questions) if (q.contentId === contentId) next.delete(q.id)
      for (const [id, target] of stagedTargets) if (target.contentId === contentId) next.delete(id)
      return next
    })
    setConfirmed((prev) => {
      const next = new Set(prev)
      for (const q of questions) if (q.contentId === contentId) next.delete(q.id)
      for (const [id, target] of stagedTargets) if (target.contentId === contentId) next.delete(id)
      return next
    })
  }, [questions, stagedTargets])

  const stageAnswer = useCallback((question: VocalQuestion, respuesta: VocalResponse) => {
    setStaged((prev) => {
      const next = new Map(prev)
      if (next.get(question.id) === respuesta) next.delete(question.id)
      else next.set(question.id, respuesta)
      return next
    })
  }, [])

  // "Editar cuadraturas" (Review) / "Dudas": a colour picked for ANY quadrature marks answers here too, under the
  // same id its question has (or would have) in this list - so it is one and the same draft as an answer marked
  // in "Preguntas". A quadrature without a doubt has no question to look up at apply time, so where it goes is
  // kept in stagedTargets. `confirmed` (2026-10-12) is separate from `respuesta`: it is true on EVERY call coming
  // from a real colour pick (editModeLogic.colorPickSteps always sets it), including the `respuesta: null` case
  // where the picked bit already matched the automatic guess - that still means the user looked at this doubt and
  // decided it, so it counts as resolved (see vocalLogic.isPending/withLocalAnswer) even though nothing is staged.
  const stageQuadrature = useCallback((id: string, contentId: string, quadrature: number, respuesta: VocalResponse | null, confirmed: boolean) => {
    setStaged((prev) => {
      if (respuesta === null ? !prev.has(id) : prev.get(id) === respuesta) return prev
      const next = new Map(prev)
      if (respuesta === null) next.delete(id)
      else next.set(id, respuesta)
      return next
    })
    setStagedTargets((prev) => {
      if (respuesta === null ? !prev.has(id) : prev.has(id)) return prev
      const next = new Map(prev)
      if (respuesta === null) next.delete(id)
      else next.set(id, { contentId, quadrature })
      return next
    })
    if (confirmed) setConfirmed((prev) => (prev.has(id) ? prev : new Set(prev).add(id)))
  }, [])

  const unstage = useCallback((questionId: string) => {
    setStaged((prev) => {
      if (!prev.has(questionId)) return prev
      const next = new Map(prev)
      next.delete(questionId)
      return next
    })
    // A real "undo": the doubt goes fully back to unresolved, not just un-staged - otherwise it would keep
    // counting as resolved via `confirmed` alone with nothing backing that up.
    setConfirmed((prev) => {
      if (!prev.has(questionId)) return prev
      const next = new Set(prev)
      next.delete(questionId)
      return next
    })
  }, [])

  // Sends every staged answer, across every track, one request at a time - sequential (not parallel) so progress
  // is meaningful and so two answers on the same track's file never race each other. Reuses answer() above
  // unchanged (same optimistic local patch per item), so each track's own pendingHere effect (VocalTab) still
  // fires review.refresh() exactly once per track, same as a single immediate answer always did.
  const applyStaged = useCallback(async () => {
    if (staged.size === 0 || applying) return
    setApplying(true)
    const entries = Array.from(staged.entries())
    setApplyProgress({ done: 0, total: entries.length })
    let outsideList = false
    for (const [questionId, respuesta] of entries) {
      const question = questions.find((q) => q.id === questionId)
      const target = stagedTargets.get(questionId)
      if (question) await answer(question, respuesta)
      else if (target) {
        // a quadrature marked in "Editar cuadraturas" that has no question in the list: same route, same payload
        const res = await reviewApi.vocalAnswer(target.contentId, target.quadrature, respuesta, kind)
        if (res.ok) outsideList = true
        else setNotice(res.message)
      }
      setApplyProgress((p) => (p ? { ...p, done: p.done + 1 } : p))
    }
    setStaged(new Map())
    setStagedTargets(new Map())
    setApplyProgress(null)
    setApplying(false)
    if (outsideList) void refresh() // those answers are new entries of the list (shown as answered questions)
  }, [staged, stagedTargets, applying, questions, answer, kind, refresh])

  return {
    kind, questions, groups, playlistsAvailable, loading, error, notice, saving, refresh, answer, undo, batchAnswer, batchUndo, removeTrack,
    staged, confirmed, stageAnswer, stageQuadrature, unstage, applying, applyProgress, applyStaged,
  }
}

/** Shared with ReviewSection.tsx: PrepareView creates ONE instance (same pattern as ReviewState) and passes it down
 * both for the per-row "Preguntas de voz sin responder (N)" chip count and for the "Vocales" tab in ReviewDetail. */
export type VocalState = ReturnType<typeof useVocalState>

/** `bars` (Melody / Rhythm questions): one bar per sample instead of the vocal score line - green when at or over the
 * threshold. The vocal chart is drawn exactly as before. */
function MiniChart({ profile, bars = false }: { profile: VocalQuestion['profile']; bars?: boolean }) {
  const W = 480
  const H = 64
  const m = chartModel(profile, { width: W, height: H })
  const path = m.points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ')
  const barW = m.points.length ? (W / m.points.length) * 0.7 : 0
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: H, background: colors.inputBg, border: `1px solid ${colors.cardBorder}`, borderRadius: 8 }}>
      <rect x={m.quadStartX} y={0} width={Math.max(0, m.quadEndX - m.quadStartX)} height={H} fill={colors.accentWash} />
      {bars && m.points.map((p, i) => (
        <rect key={i} x={p.x - barW / 2} y={p.y} width={barW} height={Math.max(0, H - p.y)} fill={p.aboveThreshold ? colors.good : colors.accent} opacity={0.85} />
      ))}
      <line x1={0} x2={W} y1={m.thresholdY} y2={m.thresholdY} stroke={colors.warn} strokeDasharray="3 3" strokeWidth={1} />
      {!bars && <path d={path} fill="none" stroke={colors.accent} strokeWidth={1.5} />}
      {!bars && m.points.filter((p) => p.aboveThreshold).map((p, i) => <circle key={i} cx={p.x} cy={p.y} r={1.6} fill={colors.good} />)}
      <line x1={m.quadStartX} x2={m.quadStartX} y1={0} y2={H} stroke={colors.textFaint} strokeWidth={1} />
      <line x1={m.quadEndX} x2={m.quadEndX} y1={0} y2={H} stroke={colors.textFaint} strokeWidth={1} />
    </svg>
  )
}

/** onMarkBeat is only offered on the question's own (main) clip, not on batch-sibling verification clips - marking
 * a beat is a real correction on the track's actual cues, not part of verifying a sibling before a batch answer. */
function AudioClip({ question, id, onMarkBeat, marking, markNotice }: {
  question: VocalQuestion
  id: string
  onMarkBeat?: (ms: number) => void
  marking?: boolean
  markNotice?: string | null
}) {
  const playerRef = useRef<ScrubbablePlayerHandle>(null)
  const exclusivity = useContext(AudioExclusivityContext)
  // 'short'/'wide' are still a pad-bounded clip around the quadrature (3s/10s of context); 'full' streams the
  // WHOLE track (point 2's "reproducción extendida real" - the pad widening alone wasn't what was asked for).
  const [mode, setMode] = useState<'short' | 'wide' | 'full'>('short')
  const pad = mode === 'wide' ? EXTENDED_CLIP_CONTEXT_PAD_SECONDS : CLIP_CONTEXT_PAD_SECONDS
  const full = mode === 'full'
  const currentTimeRef = useRef(0)
  useEffect(() => {
    if (!exclusivity) return
    exclusivity.register(id, () => playerRef.current?.pause())
    return () => exclusivity.unregister(id)
  }, [exclusivity, id])
  useEffect(() => { currentTimeRef.current = 0; setMode('short') }, [question.id])
  // Exact clip length from the backend's own numbers (question.profile), not from the browser parsing the
  // streamed ffmpeg mp3 - a piped clip has no reliable duration in its container (see vocalLogic.clipDurationForPad).
  // In 'full' mode there is no such precomputed number (the backend doesn't know the track's real length either
  // without decoding it) - duration is left to the browser's own `loadedmetadata` there, same as any normal player.
  // Rhythm questions chart three whole quadratures: there is no "first hit" inside this one to jump to.
  const kind = kindOf(question)
  const jumpTarget = kind === 'rhythm' ? null : jumpTargetInClip(question.profile, pad, full)
  return (
    <div>
      <ScrubbablePlayer
        key={mode /* a different mode is a different clip URL/duration - remount instead of reusing stale <audio> state */}
        ref={playerRef}
        src={clipUrl(question, pad, full)}
        duration={full ? undefined : clipDurationForPad(question.profile, pad)}
        onPlayingChange={(playing) => { if (playing) exclusivity?.notifyPlaying(id) }}
        onTimeUpdate={(t) => { currentTimeRef.current = t }}
      />
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 4, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 10.5, color: colors.textFaint }}>
          {question.startLabel} → {question.endLabel}{full ? ' (track completo)' : mode === 'wide' ? ` (con ${EXTENDED_CLIP_CONTEXT_PAD_SECONDS} s de contexto antes y después)` : ' (solo la cuadratura)'}
        </span>
        {kind !== 'rhythm' && (
          <button
            disabled={jumpTarget === null}
            title="Salta a la primera marca verde del gráfico, dentro de esta cuadratura, para decidir sin escuchar todo el fragmento"
            style={jumpTarget === null ? { ...smallBtn, opacity: 0.5, cursor: 'default' } : smallBtn}
            onClick={() => jumpTarget !== null && playerRef.current?.seekTo(jumpTarget)}
          >
            <Volume2 size={11} style={{ marginRight: 4, verticalAlign: -1 }} />{kind === 'melody' ? 'Ir al primer compás con melodía' : 'Ir a donde detectó voz'}
          </button>
        )}
        <button
          title="Un poco más de contexto antes y después de esta cuadratura (10 s)"
          style={mode === 'wide' ? { ...smallBtn, background: colors.accent, color: colors.accentText } : smallBtn}
          onClick={() => setMode((m) => (m === 'wide' ? 'short' : 'wide'))}
        >
          {mode === 'wide' ? 'Volver al contexto corto' : 'Escuchar más contexto'}
        </button>
        <button
          title="Reproduce el track completo, para poder ubicar con confianza dónde arranca el compás con todo el contexto musical"
          style={full ? { ...smallBtn, background: colors.accent, color: colors.accentText } : smallBtn}
          onClick={() => setMode((m) => (m === 'full' ? 'short' : 'full'))}
        >
          {full ? 'Volver al fragmento' : 'Escuchar el track completo'}
        </button>
      </div>
      {onMarkBeat && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 6 }}>
          <button
            disabled={marking}
            title="Marca, en el momento exacto donde va el reproductor ahora, dónde cae el acento real - queda guardado como corrección real del cue, no solo como una marca visual"
            style={marking ? buttonDisabled : smallBtn}
            onClick={() => onMarkBeat(absoluteMsInClip(question.profile, pad, currentTimeRef.current, full))}
          >
            Marcar acento aquí
          </button>
          {markNotice && <span style={{ fontSize: 10.5, color: colors.textFaint }}>{markNotice}</span>}
        </div>
      )}
    </div>
  )
}

function ImpactHint({ question, respuesta }: { question: VocalQuestion; respuesta: 'si' | 'no' }) {
  const impact = question.impact[respuesta]
  return <div style={{ fontSize: 10.5, color: impact.sameAsCurrent ? colors.textFaint : colors.textDim, lineHeight: 1.4 }}>{impact.text}</div>
}

/** One unified, always-visible-while-busy banner (real spinner, not just text) covering the whole "Aplicar" bulk
 * operation: every staged answer being sent, one at a time, and - once at least one track's doubts all got
 * resolved - the background review.refresh() that follows. Answering itself (picking Sí/No/No sé) never shows
 * this - it's purely local/instant; this only ever appears once the user explicitly taps Aplicar. */
function ApplyBanner({ applyProgress, reviewRefreshing }: { applyProgress: { done: number; total: number } | null; reviewRefreshing: boolean }) {
  if (!applyProgress && !reviewRefreshing) return null
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 12px', borderRadius: 8, background: colors.accentWash, color: colors.text, fontSize: 12.5, fontWeight: 600, marginBottom: 10 }}>
      <LoaderCircle size={15} className="pha-spin" style={{ flex: 'none', color: colors.accent }} />
      {applyProgress ? `Aplicando respuestas… (${applyProgress.done} / ${applyProgress.total})` : 'Actualizando revisión…'}
    </div>
  )
}

function QuestionCard({ question, draftAnswer, onSelectDraft, onSave, stagedAnswer, onUnstage, onUndo, undoing, locked, onOpenInReview, onMarkBeat, marking, markNotice }: {
  question: VocalQuestion
  /** Freshly picked this visit, not yet even staged - resets whenever the active question changes (see VocalTab).
   * null when nothing new has been picked beyond whatever's already staged/saved. */
  draftAnswer: VocalResponse | null
  onSelectDraft: (r: VocalResponse) => void
  /** "Guardar respuesta" - stages `draftAnswer` (see VocalTab/useVocalState's own comments: this is instant, no
   * network at all) and advances to the next pending question. Nothing is actually sent until the GLOBAL
   * "Aplicar" button (in ReviewSection's toolbar) is pressed, which can cover many tracks at once. */
  onSave: () => void
  /** Already staged from an earlier pick (this visit or a previous one) - survives navigating to a different
   * track and back, unlike `draftAnswer`. */
  stagedAnswer: VocalResponse | null
  onUnstage: () => void
  onUndo: () => void
  /** True only while a real network action touches THIS question specifically (the Deshacer call) - staging/
   * unstaging is instant/local and never sets this. */
  undoing: boolean
  /** True while the GLOBAL "Aplicar" bulk operation is running - locks picking/staging/undoing everywhere so
   * nothing can race the in-flight batch of saves. */
  locked: boolean
  /** Omitted entirely inside VocalTab (the per-track tab) - "jump to Para revisar" makes no sense from a tab
   * that's already inside that same track's Para-revisar detail. */
  onOpenInReview?: () => void
  onMarkBeat?: (ms: number) => void
  marking?: boolean
  markNotice?: string | null
}) {
  const hasNewDraft = draftAnswer !== null && draftAnswer !== (stagedAnswer ?? question.answer)
  const isStaged = stagedAnswer !== null
  // What each button should currently look "picked" for - priority: a fresh unsaved pick > an already-staged
  // pick > whatever's really saved.
  const effective = draftAnswer ?? stagedAnswer ?? question.answer
  const pending = hasNewDraft || isStaged
  const kind = kindOf(question)
  const pickStyle = (base: typeof buttonPrimary, picked: boolean, solidColor: string) => ({
    ...base,
    background: picked ? solidColor : base.background,
    boxShadow: picked && pending ? `0 0 0 2px ${colors.accent}` : 'none',
  })
  return (
    <div style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 16, background: colors.card }}>
      <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 2 }}>{question.track}</div>
      <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 10 }}>
        Cuadratura {question.quadrature} · {question.startLabel} → {question.endLabel} · {questionFactsLine(question)}
        {question.answerStale && <span style={{ color: colors.warn }}> · decisión vieja: cambió el análisis</span>}
      </div>
      {kind !== 'vocal' && question.reasons.length > 0 && (
        <div style={{ fontSize: 11, color: colors.textDim, marginBottom: 10 }}>{question.reasons.join(' ')}</div>
      )}
      <div style={{ marginBottom: 10 }}><AudioClip question={question} id={`main:${question.id}`} onMarkBeat={onMarkBeat} marking={marking} markNotice={markNotice} /></div>
      <div style={{ marginBottom: 10 }}><MiniChart profile={question.profile} bars={kind !== 'vocal'} /></div>
      <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 10 }}>{CHART_CAPTION[kind]}</div>

      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 6, marginBottom: 12, padding: '8px 10px', background: colors.inputBg, borderRadius: 8 }}>
        <HelpCircle size={14} style={{ flex: 'none', marginTop: 1, color: colors.textFaint }} />
        <div style={{ fontSize: 11, color: colors.textDim, lineHeight: 1.5 }}>{HELP_TEXT_BY_KIND[kind]}</div>
      </div>

      <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 8 }}>{QUESTION_TEXT[kind]}</div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
        <div>
          <button disabled={locked} style={pickStyle(buttonPrimary, effective === 'si', colors.goodSolid)} onClick={() => onSelectDraft('si')}>Sí</button>
          <div style={{ maxWidth: 220, marginTop: 4 }}><ImpactHint question={question} respuesta="si" /></div>
        </div>
        <div>
          <button disabled={locked} style={pickStyle(buttonPrimary, effective === 'no', colors.dangerSolid)} onClick={() => onSelectDraft('no')}>No</button>
          <div style={{ maxWidth: 220, marginTop: 4 }}><ImpactHint question={question} respuesta="no" /></div>
        </div>
        <button disabled={locked} style={{ ...pickStyle(buttonSecondary, effective === 'no_se', colors.accent), alignSelf: 'flex-start' }} onClick={() => onSelectDraft('no_se')}>
          No sé
        </button>
      </div>

      {hasNewDraft && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
          <button disabled={locked} style={locked ? buttonDisabled : buttonPrimary} onClick={onSave}>Guardar respuesta</button>
          <span style={{ fontSize: 11, color: colors.textFaint }}>Elegiste «{ANSWER_LABEL[draftAnswer]}» - tocá Guardar para marcarla (se aplica junto con las demás).</span>
        </div>
      )}

      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 11, color: colors.textFaint }}>
          Estado: {isStaged && !hasNewDraft ? `Marcada «${ANSWER_LABEL[stagedAnswer]}» - sin aplicar` : answerStatusLabel(question)}
        </span>
        {isStaged && !hasNewDraft ? (
          <button disabled={locked} style={smallBtn} onClick={onUnstage}>
            <RotateCcw size={11} style={{ marginRight: 4, verticalAlign: -1 }} />Quitar marca
          </button>
        ) : (
          <button disabled={locked || undoing || question.answer === null} style={question.answer === null ? buttonDisabled : smallBtn} onClick={onUndo}>
            {undoing ? <LoaderCircle size={11} className="pha-spin" style={{ marginRight: 4, verticalAlign: -1 }} /> : <RotateCcw size={11} style={{ marginRight: 4, verticalAlign: -1 }} />}
            Deshacer
          </button>
        )}
        {onOpenInReview && (
          <button title="Seleccioná este track en «Para revisar» para aprobarlo y escribirlo" style={smallBtn} onClick={onOpenInReview}>
            Ver este track en «Para revisar»
          </button>
        )}
      </div>
    </div>
  )
}

/** The "Vocales" tab of a single track's ReviewDetail (replaces the old standalone, cross-track "Vocales" section -
 * that one's own global Anterior/Siguiente queue and playlist filter don't apply once this is scoped to one track).
 * `vocal` is the ONE shared VocalState instance (PrepareView), same pattern as `review`/ReviewState.
 *
 * ANSWERING IS LOCAL UNTIL A GLOBAL "APLICAR" (per the explicit redesign): picking Sí/No/No sé only sets a local
 * `draftAnswer` for the CURRENT question (resets when you move to a different one) - "Guardar respuesta" then
 * STAGES it in `vocal.staged` (instant, no network at all) and advances to the next pending question. Staging
 * lives in the shared useVocalState() hook, NOT in this component, specifically so it survives navigating to a
 * DIFFERENT track's own Vocales tab (a fresh VocalTab instance) - answer several tracks' worth of doubts, then
 * hit the ONE global "Aplicar" button in ReviewSection.tsx's toolbar to send everything, across every track, in
 * one batch. Nothing here ever triggers that send by itself. */
export default function VocalTab({ vocal, melody, rhythm, review, entry, jumpTarget, onJumpConsumed }: {
  vocal: VocalState
  melody?: VocalState
  rhythm?: VocalState
  review: ReviewState
  entry: ReviewEntry
  /** Set by a "Responder" button on a cue flag's clickable time (ReviewSection.tsx) - jumps straight to that
   * question instead of wherever KindTab's own index already was. Consumed once (onJumpConsumed), so it never
   * re-fires on an unrelated re-render. */
  jumpTarget?: { kind: QuestionKind; quadrature: number } | null
  onJumpConsumed?: () => void
}) {
  // "Preguntas" (2026-10-02): the same tab for the three bits. Each kind has its own VocalState (AppShell), and the
  // card/audio/buttons/staging below are shared unchanged; only the selected kind's questions are shown.
  const states: Record<QuestionKind, VocalState | undefined> = { vocal, melody, rhythm }
  const [kind, setKind] = useState<QuestionKind>('vocal')
  useEffect(() => {
    if (jumpTarget && states[jumpTarget.kind]) setKind(jumpTarget.kind)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jumpTarget])
  const qcid = questionContentId(entry)
  const pendingFor = (k: QuestionKind) => (states[k]?.questions ?? []).filter((q) => q.contentId === qcid && isPending(q)).length
  const totalFor = (k: QuestionKind) => (states[k]?.questions ?? []).filter((q) => q.contentId === qcid).length
  const active = states[kind] ?? vocal
  return (
    <div>
      <div style={{ display: 'flex', gap: 6, marginBottom: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        {QUESTION_KINDS.filter((k) => states[k]).map((k) => {
          const pending = pendingFor(k)
          return (
            <button key={k} onClick={() => setKind(k)} style={{ ...smallBtn, ...(kind === k ? { background: colors.accent, color: colors.accentText } : {}) }}>
              {KIND_LABEL[k]}{totalFor(k) ? ` (${pending ? `${pending} sin responder` : totalFor(k)})` : ''}
            </button>
          )
        })}
      </div>
      <KindTab
        key={kind}
        kind={kind}
        vocal={active}
        review={review}
        entry={entry}
        jumpQuadrature={jumpTarget && jumpTarget.kind === kind ? jumpTarget.quadrature : null}
        onJumpConsumed={onJumpConsumed}
      />
    </div>
  )
}

const NO_DOUBTS_TEXT: Record<QuestionKind, string> = {
  vocal: 'Este track no tiene dudas de voz.',
  melody: 'Este track no tiene dudas de melodía (o no tiene melodía calculada).',
  rhythm: 'Este track no tiene cambios de ritmo dudosos.',
}

function KindTab({ kind, vocal, review, entry, jumpQuadrature, onJumpConsumed }: {
  kind: QuestionKind
  vocal: VocalState
  review: ReviewState
  entry: ReviewEntry
  /** A specific quadrature to jump straight to (see VocalTab's own jumpTarget) - null/undefined means "no jump
   * pending", the normal case. */
  jumpQuadrature?: number | null
  onJumpConsumed?: () => void
}) {
  const qcid = useMemo(() => questionContentId(entry), [entry])
  const trackQuestions = useMemo(() => vocal.questions.filter((q) => q.contentId === qcid), [vocal.questions, qcid])
  const [index, setIndex] = useState(0)
  const [draftAnswer, setDraftAnswer] = useState<VocalResponse | null>(null)
  const [undoingId, setUndoingId] = useState<string | null>(null)

  useEffect(() => {
    if (jumpQuadrature == null) return
    const i = trackQuestions.findIndex((q) => q.quadrature === jumpQuadrature)
    if (i >= 0) setIndex(i)
    onJumpConsumed?.()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jumpQuadrature, trackQuestions])

  // A staged-but-not-yet-sent answer, or a plain confirm (colour picked, bit unchanged), counts as "resolved" for
  // navigation/progress purposes, same as a real saved one - purely local math, never touches vocal.questions itself.
  const displayQuestions = useMemo(
    () => trackQuestions.map((q) => withLocalAnswer(q, vocal.staged.get(q.id), vocal.confirmed.has(q.id))),
    [trackQuestions, vocal.staged, vocal.confirmed],
  )

  const progress = progressOf(displayQuestions)
  const safeIndex = trackQuestions.length ? Math.min(index, trackQuestions.length - 1) : 0
  const current = trackQuestions[safeIndex]
  // Plain sequential paging - NOT "jump to the next still-pending one". That skip-ahead behavior meant that once
  // every doubt on a track was staged (marked but not yet applied), there was nothing "pending" left to jump to
  // and both buttons went dead - exactly the "no me deja hacer Siguiente" bug. Anterior/Siguiente now always work
  // as long as there's another question in either direction, staged/answered or not, so you can freely revisit
  // what you already marked (e.g. after leaving the track and coming back).
  const prevIdx = safeIndex > 0 ? safeIndex - 1 : -1
  const nextIdx = safeIndex < trackQuestions.length - 1 ? safeIndex + 1 : -1

  const goTo = (i: number) => setIndex(i)

  useEffect(() => setDraftAnswer(null), [current?.id])

  // Real (already-saved) answers only ever change via the global Aplicar (elsewhere) or Deshacer below - once
  // every doubt on THIS track is truly resolved (not just staged), the cue/flag-dependent "Corregir cues" tab
  // needs to hear about it. Fires exactly once per track, same as always.
  const pendingHere = useMemo(() => trackQuestions.filter(isPending).length, [trackQuestions])
  const prevPendingHere = useRef(pendingHere)
  useEffect(() => {
    if (prevPendingHere.current > 0 && pendingHere === 0) void review.refresh()
    prevPendingHere.current = pendingHere
  }, [pendingHere, review])

  const selectDraft = (respuesta: VocalResponse) => setDraftAnswer((prev) => (prev === respuesta ? null : respuesta))

  const saveDraft = () => {
    if (!current || draftAnswer === null) return
    const target = current
    const respuesta = draftAnswer
    vocal.stageAnswer(target, respuesta)
    setDraftAnswer(null)

    // Auto-advance to the next unresolved question immediately - staging is instant, nothing to wait on.
    const virtual = trackQuestions.map((q) => (q.id === target.id ? withLocalAnswer(q, respuesta, true) : withLocalAnswer(q, vocal.staged.get(q.id), vocal.confirmed.has(q.id))))
    const nextIdx = nextPendingIndex(virtual, safeIndex)
    if (nextIdx !== -1) setIndex(nextIdx)
  }

  const handleUndo = async () => {
    if (!current) return
    setUndoingId(current.id)
    await vocal.undo(current)
    setUndoingId(null)
  }

  const [marking, setMarking] = useState(false)
  const [markNotice, setMarkNotice] = useState<string | null>(null)
  useEffect(() => setMarkNotice(null), [current?.id])
  const handleMarkBeat = async (ms: number) => {
    setMarking(true)
    setMarkNotice(null)
    const res = await reviewApi.vocalMarkBeat(entry.key, ms)
    setMarking(false)
    setMarkNotice(res.ok ? 'Acento marcado: queda guardado como corrección del cue, revisalo en la pestaña de cues.' : res.message)
  }

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 11, color: colors.textFaint }}>{trackQuestions.length ? progressText(progress) : (kind === 'vocal' ? 'Sin dudas de voz para este track' : NO_DOUBTS_TEXT[kind])}</span>
      </div>
      {vocal.error && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 8 }}>{vocal.error}</div>}
      {vocal.notice && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 8 }}>{vocal.notice}</div>}
      <ApplyBanner applyProgress={vocal.applyProgress} reviewRefreshing={review.loading && !vocal.applying} />

      {vocal.loading && <SkeletonRows rows={3} height={36} gap={6} />}
      {!vocal.loading && !current && <div style={{ fontSize: 12, color: colors.textFaint, padding: 14 }}>{NO_DOUBTS_TEXT[kind]}</div>}
      {current && (
        <>
          {trackQuestions.length > 1 && (
            <div style={{ display: 'flex', gap: 6, marginBottom: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <button style={smallBtn} disabled={prevIdx === -1} onClick={() => goTo(prevIdx)}>◀ Anterior</button>
              <button style={smallBtn} disabled={nextIdx === -1} onClick={() => goTo(nextIdx)}>Siguiente ▶</button>
              <span style={{ fontSize: 11, color: colors.textFaint }}>{safeIndex + 1} de {trackQuestions.length}</span>
              {/* One dot per question in this track - filled when marked (staged, not yet applied) or already
                  saved, hollow otherwise, ring on whichever one is currently open. So paging with Anterior/
                  Siguiente after leaving and coming back still shows at a glance which doubts you already
                  went through. */}
              <div style={{ display: 'flex', gap: 4, marginLeft: 4 }}>
                {trackQuestions.map((q, i) => {
                  const done = vocal.staged.has(q.id) || vocal.confirmed.has(q.id) || q.answer !== null
                  return (
                    <button
                      key={q.id}
                      title={`Cuadratura ${q.quadrature}${done ? ' - marcada' : ''}`}
                      onClick={() => goTo(i)}
                      style={{
                        width: 9,
                        height: 9,
                        padding: 0,
                        borderRadius: '50%',
                        border: `1px solid ${i === safeIndex ? colors.text : done ? colors.accent : colors.cardBorder}`,
                        background: done ? colors.accent : 'transparent',
                        cursor: 'pointer',
                      }}
                    />
                  )
                })}
              </div>
            </div>
          )}
          <QuestionCard
            question={current}
            draftAnswer={draftAnswer}
            onSelectDraft={selectDraft}
            onSave={saveDraft}
            stagedAnswer={vocal.staged.get(current.id) ?? null}
            onUnstage={() => vocal.unstage(current.id)}
            onUndo={() => void handleUndo()}
            undoing={undoingId === current.id}
            locked={vocal.applying}
            onMarkBeat={handleMarkBeat}
            marking={marking}
            markNotice={markNotice}
          />
        </>
      )}
      <div style={{ fontSize: 10, color: colors.textFaint, marginTop: 10 }}>
        {ANSWER_LABEL.no_se}: se usa el resultado automático de siempre. Tu respuesta manda sobre cualquier regla automática.
      </div>
    </div>
  )
}
