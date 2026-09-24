// "Vocales" - one doubt question at a time: does this quadrature actually contain vocals? Every answer is saved
// server-side (data/vocal_answers) and wins over the automatic rule; "no sé" or leaving it unanswered keeps the
// automatic result. Never writes to Rekordbox by itself - a track whose cues change from an answer falls back into
// "Para revisar" (VOCAL_ANSWER_CHANGED), where the user must look at the preview and approve it again.
//
// VocalTab (below) is the "Vocales" tab of a single track's ReviewDetail - scoped to just that track's own
// questions. useVocalState/VocalState are shared with ReviewSection.tsx: PrepareView creates ONE instance, used
// both for this tab and for the "Preguntas de voz sin responder (N)" chip count on each row of the track list.
//
// Answering also offers to apply the same response to the track's other pending doubts (never automatic: the
// exact list is shown, each row individually verifiable - its own mini player + mini chart, collapsed by default -
// and individually excludable; nothing is saved until the user confirms).
//
// Answering/undoing never re-fetches the whole question list (that spawns Python and can take seconds, and a
// second click during that wait could land on stale data): the result is applied to local state immediately, and
// only a playlist change re-fetches everything. See vocalLogic.applyLocalAnswer/adjustGroupPending.
//
// Every audio player in this section (the question's own clip and each expanded batch-sibling's clip) shares one
// AudioExclusivityContext so starting one always pauses any other - never two clips playing at once.
import { useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, ChevronRight, HelpCircle, RotateCcw, Volume2 } from 'lucide-react'
import { colors, buttonPrimary, buttonDisabled, buttonSecondary } from '../app/theme'
import { reviewApi } from './reviewApi'
import ScrubbablePlayer, { type ScrubbablePlayerHandle } from './ScrubbablePlayer'
import type { PlaylistGroup, ReviewEntry } from './reviewLogic'
import type { ReviewState } from './ReviewSection'
import { AudioExclusivityContext } from './audioExclusivity'
import DeleteTrackDialog from './DeleteTrackDialog'
import {
  ANSWER_LABEL, CLIP_CONTEXT_PAD_SECONDS, EXTENDED_CLIP_CONTEXT_PAD_SECONDS, HELP_TEXT, absoluteMsInClip, adjacentPendingIndex, adjustGroupPending,
  answerStatusLabel, applyLocalAnswer, batchButtonLabel, batchConfirmLabel, chartModel, clipDurationForPad, clipUrl, coveragePercentLabel,
  defaultBatchSelection, findQuestion, firstVocalHitOffsetSeconds, isPending, nextPendingIndex,
  progressOf, progressText, removeTrackQuestions, selectedQuadratures, sortSiblings, toggleBatchSelection,
  type VocalQuestion, type VocalResponse, type VocalSibling,
} from './vocalLogic'

const smallBtn = { ...buttonSecondary, padding: '3px 8px', fontSize: 11 } as const
// A short pause after answering so the highlighted button/"Estado" line is actually seen before the view moves on
// (the user can still navigate manually at any time - this only paces the automatic step).
const ANSWER_PAUSE_MS = 900

interface BatchOffer {
  contentId: string
  track: string
  respuesta: VocalResponse
  siblings: VocalSibling[]
}

interface LastBatch {
  contentId: string
  track: string
  quadratures: number[]
  groups: string[]
}

export function useVocalState() {
  const [questions, setQuestions] = useState<VocalQuestion[]>([])
  const [groups, setGroups] = useState<PlaylistGroup[]>([])
  const [playlistsAvailable, setPlaylistsAvailable] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const refresh = useCallback(async (playlist?: string) => {
    setLoading(true)
    setError(null)
    const res = await reviewApi.vocalList(playlist)
    if (res.ok) {
      setQuestions(res.data.questions)
      setGroups(res.data.groups)
      setPlaylistsAvailable(res.data.playlistsAvailable)
    } else setError(res.message)
    setLoading(false)
  }, [])

  // Every mutation below: ONE network call, then an OPTIMISTIC local update - never a full list refresh.
  const answer = useCallback(async (q: VocalQuestion, respuesta: VocalResponse): Promise<string | null> => {
    setSaving(true)
    setNotice(null)
    const res = await reviewApi.vocalAnswer(q.contentId, q.quadrature, respuesta)
    setSaving(false)
    if (!res.ok) {
      setNotice(res.message)
      return null
    }
    const wasPending = isPending(q)
    setQuestions((qs) => applyLocalAnswer(qs, q.contentId, [q.quadrature], respuesta, new Date().toISOString()))
    if (wasPending) setGroups((gs) => adjustGroupPending(gs, q.groups, -1))
    return res.data.message
  }, [])

  const undo = useCallback(async (q: VocalQuestion): Promise<string | null> => {
    setSaving(true)
    setNotice(null)
    const res = await reviewApi.vocalUndo(q.contentId, q.quadrature)
    setSaving(false)
    if (!res.ok) {
      setNotice(res.message)
      return null
    }
    const wasPending = isPending(q)
    setQuestions((qs) => applyLocalAnswer(qs, q.contentId, [q.quadrature], null, null))
    if (!wasPending) setGroups((gs) => adjustGroupPending(gs, q.groups, 1))
    return res.data.message
  }, [])

  const batchAnswer = useCallback(async (contentId: string, quadratures: number[], respuesta: VocalResponse, groupIds: string[]): Promise<string | null> => {
    setSaving(true)
    setNotice(null)
    const res = await reviewApi.vocalBatchAnswer(contentId, quadratures, respuesta)
    setSaving(false)
    if (!res.ok) {
      setNotice(res.message)
      return null
    }
    setQuestions((qs) => applyLocalAnswer(qs, contentId, quadratures, respuesta, new Date().toISOString()))
    setGroups((gs) => adjustGroupPending(gs, groupIds, -quadratures.length))
    return res.data.message
  }, [])

  const batchUndo = useCallback(async (contentId: string, quadratures: number[], groupIds: string[]): Promise<string | null> => {
    setSaving(true)
    setNotice(null)
    const res = await reviewApi.vocalBatchUndo(contentId, quadratures)
    setSaving(false)
    if (!res.ok) {
      setNotice(res.message)
      return null
    }
    setQuestions((qs) => applyLocalAnswer(qs, contentId, quadratures, null, null))
    setGroups((gs) => adjustGroupPending(gs, groupIds, quadratures.length))
    return res.data.message
  }, [])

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
  }, [questions])

  return { questions, groups, playlistsAvailable, loading, error, notice, saving, refresh, answer, undo, batchAnswer, batchUndo, removeTrack }
}

/** Shared with ReviewSection.tsx: PrepareView creates ONE instance (same pattern as ReviewState) and passes it down
 * both for the per-row "Preguntas de voz sin responder (N)" chip count and for the "Vocales" tab in ReviewDetail. */
export type VocalState = ReturnType<typeof useVocalState>

function MiniChart({ profile }: { profile: VocalQuestion['profile'] }) {
  const W = 480
  const H = 64
  const m = chartModel(profile, { width: W, height: H })
  const path = m.points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ')
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: H, background: colors.inputBg, border: `1px solid ${colors.cardBorder}`, borderRadius: 8 }}>
      <rect x={m.quadStartX} y={0} width={Math.max(0, m.quadEndX - m.quadStartX)} height={H} fill={colors.accentWash} />
      <line x1={0} x2={W} y1={m.thresholdY} y2={m.thresholdY} stroke={colors.warn} strokeDasharray="3 3" strokeWidth={1} />
      <path d={path} fill="none" stroke={colors.accent} strokeWidth={1.5} />
      {m.points.filter((p) => p.aboveThreshold).map((p, i) => <circle key={i} cx={p.x} cy={p.y} r={1.6} fill={colors.good} />)}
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
  const jumpTarget = firstVocalHitOffsetSeconds(question.profile)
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
          {question.startLabel} → {question.endLabel}{full ? ' (track completo)' : ' (con un poco de contexto antes y después)'}
        </span>
        <button
          disabled={jumpTarget === null}
          title="Salta a la primera marca verde del gráfico, dentro de esta cuadratura, para decidir sin escuchar todo el fragmento"
          style={jumpTarget === null ? { ...smallBtn, opacity: 0.5, cursor: 'default' } : smallBtn}
          onClick={() => jumpTarget !== null && playerRef.current?.seekTo(jumpTarget)}
        >
          <Volume2 size={11} style={{ marginRight: 4, verticalAlign: -1 }} />Ir a donde detectó voz
        </button>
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

/** Minimal, non-repeating "guardando" feedback - the answer itself is confirmed by the highlighted button and the
 * existing "Estado: …" line right below, not by a separate box repeating the impact text already previewed. */
function SaveStatus({ saving }: { saving: boolean }) {
  if (!saving) return null
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 10px', borderRadius: 8, background: colors.inputBg, color: colors.textDim, fontSize: 12, marginBottom: 10 }}>
      Guardando…
    </div>
  )
}

/** One batch candidate: text summary + checkbox always visible; its own mini player ("ir a donde detectó voz") and
 * mini score chart only render once expanded, so a long list stays scannable. */
function SiblingRow({ sibling, question, checked, onToggleChecked }: { sibling: VocalSibling; question: VocalQuestion | undefined; checked: boolean; onToggleChecked: () => void }) {
  const [expanded, setExpanded] = useState(false)
  return (
    <div style={{ borderBottom: `1px solid ${colors.rowDivider}` }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 10px', fontSize: 11.5 }}>
        <input type="checkbox" checked={checked} onChange={onToggleChecked} style={{ flex: 'none' }} />
        <span style={{ flex: 1, cursor: 'pointer' }} onClick={onToggleChecked}>
          Cuadratura {sibling.quadrature} · {sibling.startLabel} → {sibling.endLabel} · cobertura real {coveragePercentLabel(sibling.coverage)}
        </span>
        {sibling.similar && <span style={{ fontSize: 9.5, fontWeight: 700, padding: '2px 6px', borderRadius: 999, background: colors.accentWash, color: colors.accent, whiteSpace: 'nowrap' }}>muy parecida</span>}
        <button
          disabled={!question}
          title={question ? 'Escuchar esta cuadratura y ver su gráfico antes de decidir' : 'Todavía no tengo el audio de esta cuadratura cargado'}
          style={{ ...smallBtn, flex: 'none', opacity: question ? 1 : 0.5 }}
          onClick={() => setExpanded((v) => !v)}
        >
          {expanded ? <ChevronDown size={11} style={{ verticalAlign: -1 }} /> : <ChevronRight size={11} style={{ verticalAlign: -1 }} />} Verificar
        </button>
      </div>
      {expanded && question && (
        <div style={{ padding: '0 10px 10px 34px' }}>
          <div style={{ marginBottom: 6 }}><AudioClip question={question} id={`sibling:${question.id}`} /></div>
          <MiniChart profile={question.profile} />
        </div>
      )}
    </div>
  )
}

function BatchDialog({ offer, questions, onCancel, onConfirm, saving }: {
  offer: BatchOffer
  questions: VocalQuestion[]
  onCancel: () => void
  onConfirm: (quadratures: number[]) => void
  saving: boolean
}) {
  const sorted = useMemo(() => sortSiblings(offer.siblings), [offer.siblings])
  const [selected, setSelected] = useState(() => defaultBatchSelection(sorted))
  useEffect(() => setSelected(defaultBatchSelection(sorted)), [sorted])
  const chosen = selectedQuadratures(sorted, selected)
  return (
    <div style={{ border: `1px solid ${colors.accent}`, borderRadius: 10, padding: 12, marginTop: 10, background: colors.raised }}>
      <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 2 }}>{batchButtonLabel(offer.siblings)}</div>
      <div style={{ fontSize: 10.5, color: colors.textFaint, marginBottom: 8 }}>
        Respuesta a aplicar: <b>{ANSWER_LABEL[offer.respuesta]}</b>. Tocá «Verificar» para escuchar y ver el gráfico de cada una antes de decidir; desmarcá las que no quieras incluir.
      </div>
      <div style={{ maxHeight: 300, overflowY: 'auto', marginBottom: 10, border: `1px solid ${colors.cardBorder}`, borderRadius: 8 }}>
        {sorted.map((s) => (
          <SiblingRow
            key={s.quadrature}
            sibling={s}
            question={findQuestion(questions, offer.contentId, s.quadrature)}
            checked={selected.has(s.quadrature)}
            onToggleChecked={() => setSelected((prev) => toggleBatchSelection(prev, s.quadrature))}
          />
        ))}
      </div>
      <div style={{ display: 'flex', gap: 8 }}>
        <button disabled={saving || chosen.length === 0} style={chosen.length && !saving ? buttonPrimary : buttonDisabled} onClick={() => onConfirm(chosen)}>{batchConfirmLabel(chosen.length)}</button>
        <button disabled={saving} style={smallBtn} onClick={onCancel}>Cancelar</button>
      </div>
    </div>
  )
}

function QuestionCard({ question, onAnswer, onUndo, saving, onOpenInReview, onDeleted, onMarkBeat, marking, markNotice }: {
  question: VocalQuestion
  onAnswer: (r: VocalResponse) => void
  onUndo: () => void
  saving: boolean
  /** Omitted entirely inside VocalTab (the per-track tab) - "jump to Para revisar" makes no sense from a tab
   * that's already inside that same track's Para-revisar detail. */
  onOpenInReview?: () => void
  onDeleted: (contentId: string) => void
  onMarkBeat?: (ms: number) => void
  marking?: boolean
  markNotice?: string | null
}) {
  return (
    <div style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 16, background: colors.card }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 10 }}>
        <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 2 }}>{question.track}</div>
        <DeleteTrackDialog entryKey={question.contentId} onDeleted={onDeleted} />
      </div>
      <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 10 }}>
        Cuadratura {question.quadrature} · {question.startLabel} → {question.endLabel} · cobertura real {coveragePercentLabel(question.coverage)}
        {question.answerStale && <span style={{ color: colors.warn }}> · decisión vieja: cambió el análisis</span>}
      </div>
      <div style={{ marginBottom: 10 }}><AudioClip question={question} id={`main:${question.id}`} onMarkBeat={onMarkBeat} marking={marking} markNotice={markNotice} /></div>
      <div style={{ marginBottom: 10 }}><MiniChart profile={question.profile} /></div>
      <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 10 }}>
        Línea punteada: nivel a partir del cual el sistema considera que hay voz. Puntos verdes: donde lo detectó. Franja: esta cuadratura.
      </div>

      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 6, marginBottom: 12, padding: '8px 10px', background: colors.inputBg, borderRadius: 8 }}>
        <HelpCircle size={14} style={{ flex: 'none', marginTop: 1, color: colors.textFaint }} />
        <div style={{ fontSize: 11, color: colors.textDim, lineHeight: 1.5 }}>{HELP_TEXT}</div>
      </div>

      <SaveStatus saving={saving} />

      <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 8 }}>¿Esta cuadratura contiene voz?</div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
        <div>
          <button disabled={saving} style={{ ...buttonPrimary, background: question.answer === 'si' ? colors.goodSolid : buttonPrimary.background }} onClick={() => onAnswer('si')}>Sí</button>
          <div style={{ maxWidth: 220, marginTop: 4 }}><ImpactHint question={question} respuesta="si" /></div>
        </div>
        <div>
          <button disabled={saving} style={{ ...buttonPrimary, background: question.answer === 'no' ? colors.dangerSolid : buttonPrimary.background }} onClick={() => onAnswer('no')}>No</button>
          <div style={{ maxWidth: 220, marginTop: 4 }}><ImpactHint question={question} respuesta="no" /></div>
        </div>
        <button disabled={saving} style={{ ...buttonSecondary, alignSelf: 'flex-start' }} onClick={() => onAnswer('no_se')}>No sé</button>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 11, color: colors.textFaint }}>Estado: {answerStatusLabel(question)}</span>
        <button disabled={saving || question.answer === null} style={question.answer === null ? buttonDisabled : smallBtn} onClick={onUndo}>
          <RotateCcw size={11} style={{ marginRight: 4, verticalAlign: -1 }} />Deshacer
        </button>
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
 * that one's own global Anterior/Siguiente queue and playlist filter don't apply once this is scoped to one track;
 * the batch-apply-to-siblings flow does still apply unchanged, since a sibling was always "another doubtful
 * quadrature of the SAME track" by construction). `vocal` is the ONE shared VocalState instance (PrepareView), same
 * pattern as `review`/ReviewState - so answering here is immediately reflected in the row list's chip count too. */
export default function VocalTab({ vocal, review, entry }: { vocal: VocalState; review: ReviewState; entry: ReviewEntry }) {
  const trackQuestions = useMemo(() => vocal.questions.filter((q) => q.contentId === entry.contentId), [vocal.questions, entry.contentId])
  const [index, setIndex] = useState(0)
  const [batchOffer, setBatchOffer] = useState<BatchOffer | null>(null)
  const [lastBatch, setLastBatch] = useState<LastBatch | null>(null)
  const advanceTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const clearAdvanceTimer = () => {
    if (advanceTimer.current !== null) {
      clearTimeout(advanceTimer.current)
      advanceTimer.current = null
    }
  }
  useEffect(() => clearAdvanceTimer, [])

  const progress = progressOf(trackQuestions)
  const safeIndex = trackQuestions.length ? Math.min(index, trackQuestions.length - 1) : 0
  const current = trackQuestions[safeIndex]
  // Manual Anterior/Siguiente skip already-answered quadraturas - individually or via a batch apply - same as the
  // automatic advance after answering. -1 means there is nothing pending in that direction.
  const prevPendingIdx = adjacentPendingIndex(trackQuestions, safeIndex, -1)
  const nextPendingIdx = adjacentPendingIndex(trackQuestions, safeIndex, 1)

  const goTo = (i: number) => {
    clearAdvanceTimer()
    setIndex(i)
    setBatchOffer(null)
  }

  // Captured at answer time: where to land once the (possible) batch offer / pause for THIS answer is resolved.
  const advanceTarget = safeIndex

  const advanceToNextPending = () => {
    const next = nextPendingIndex(trackQuestions, advanceTarget)
    setIndex(next === -1 ? advanceTarget : next)
  }

  const handleAnswer = async (respuesta: VocalResponse) => {
    if (!current) return
    const { contentId, quadrature, track } = current
    const message = await vocal.answer(current, respuesta)
    if (message === null) return // failed - vocal.notice already shows why; stay put
    const sib = await reviewApi.vocalSiblings(contentId, quadrature)
    if (sib.ok && sib.data.siblings.length > 0) {
      setBatchOffer({ contentId, track, respuesta, siblings: sib.data.siblings })
      return // stay on this question - the batch offer is only visible here, never skipped past unseen
    }
    clearAdvanceTimer()
    advanceTimer.current = setTimeout(advanceToNextPending, ANSWER_PAUSE_MS)
  }
  const handleUndo = async () => {
    if (!current) return
    clearAdvanceTimer()
    setBatchOffer(null)
    await vocal.undo(current)
  }
  const dismissBatchOffer = () => {
    setBatchOffer(null)
    advanceToNextPending()
  }
  const confirmBatch = async (quadratures: number[]) => {
    if (!batchOffer) return
    const message = await vocal.batchAnswer(batchOffer.contentId, quadratures, batchOffer.respuesta, current?.groups ?? [])
    if (message) setLastBatch({ contentId: batchOffer.contentId, track: batchOffer.track, quadratures, groups: current?.groups ?? [] })
    dismissBatchOffer()
  }
  const undoLastBatch = async () => {
    if (!lastBatch) return
    await vocal.batchUndo(lastBatch.contentId, lastBatch.quadratures, lastBatch.groups)
    setLastBatch(null)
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
        <span style={{ fontSize: 11, color: colors.textFaint }}>{trackQuestions.length ? progressText(progress) : 'Sin dudas de voz para este track'}</span>
      </div>
      {vocal.error && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 8 }}>{vocal.error}</div>}
      {vocal.notice && <div style={{ color: colors.danger, fontSize: 12, marginBottom: 8 }}>{vocal.notice}</div>}
      {lastBatch && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 11, color: colors.good, marginBottom: 8 }}>
          Se aplicó a {lastBatch.quadratures.length} {lastBatch.quadratures.length === 1 ? 'cuadratura más' : 'cuadraturas más'} de {lastBatch.track}.
          <button style={smallBtn} onClick={() => void undoLastBatch()}>Deshacer lote</button>
        </div>
      )}

      {vocal.loading && <div style={{ fontSize: 12, color: colors.textFaint }}>Cargando…</div>}
      {!vocal.loading && !current && <div style={{ fontSize: 12, color: colors.textFaint, padding: 14 }}>Este track no tiene dudas de voz.</div>}
      {current && (
        <>
          {trackQuestions.length > 1 && (
            <div style={{ display: 'flex', gap: 6, marginBottom: 8 }}>
              <button style={smallBtn} disabled={prevPendingIdx === -1} onClick={() => goTo(prevPendingIdx)}>◀ Anterior</button>
              <button style={smallBtn} disabled={nextPendingIdx === -1} onClick={() => goTo(nextPendingIdx)}>Siguiente ▶</button>
              <span style={{ fontSize: 11, color: colors.textFaint, alignSelf: 'center' }}>{safeIndex + 1} de {trackQuestions.length}</span>
            </div>
          )}
          <QuestionCard
            question={current}
            onAnswer={(r) => void handleAnswer(r)}
            onUndo={() => void handleUndo()}
            saving={vocal.saving}
            onMarkBeat={handleMarkBeat}
            marking={marking}
            markNotice={markNotice}
            onDeleted={(contentId) => {
              vocal.removeTrack(contentId)
              review.removeEntry(contentId)
            }}
          />
          {batchOffer && batchOffer.contentId === current.contentId && (
            <BatchDialog offer={batchOffer} questions={vocal.questions} saving={vocal.saving} onCancel={dismissBatchOffer} onConfirm={(qs) => void confirmBatch(qs)} />
          )}
        </>
      )}
      <div style={{ fontSize: 10, color: colors.textFaint, marginTop: 10 }}>
        {ANSWER_LABEL.no_se}: se usa el resultado automático de siempre. Tu respuesta manda sobre cualquier regla automática.
      </div>
    </div>
  )
}
