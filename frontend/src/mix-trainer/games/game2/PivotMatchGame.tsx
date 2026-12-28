// GAME 2: PIVOT MATCH - main UI. Track A and Track B are shown side by side
// using the SAME CDJScreen component as the dual-deck POC and Game 1 - no
// new waveform renderer, no new marker style beyond the solid/glow options
// added to the shared Marker type (see markers.ts). The only new functional
// wiring is CDJScreen's optional `onOverviewPointer` prop (see
// CDJScreen.tsx / CDJOverview.tsx), which reports pointer down/move/up on
// Track A's overview as a fraction of its width; everything visual besides
// the markers described below is untouched.
//
// TWO-STEP ANSWER FLOW (confirmed):
//   1) pointerdown/pointermove on Track A's overview -> snap to the nearest
//      REAL beat (pivotMatchEngine's snapToNearestBeat) -> store as
//      `selectedBeatTimeSeconds`. Never evaluated yet.
//   2) pointerup -> selectedBeatTimeSeconds stays where it was. Still not
//      evaluated.
//   3) ENVIAR button (disabled until a selection exists) -> takes
//      selectedBeatTimeSeconds as the final answer, computes error/bucket/
//      validity, and reveals the result. Nothing is scored before this.
import { useEffect, useRef, useState } from 'react'
import { loadRealTrackWaveform, type RealTrackWaveform } from '../../../data/realWaveformData'
import { loadEligibleTracks, loadPssiBoundaries, loadQuadratureGrid } from '../../shared/gameData'
import { loadBeatGrid } from '../../shared/beatGridData'
import {
  buildValidQuestions,
  classifyClick,
  DEFAULT_TIMER_SECONDS,
  DEFAULT_VALID_WINDOW_BEATS,
  drawPlayableQuestion,
  isWithinValidWindow,
  snapToNearestBeat,
  TIMER_OPTIONS_SECONDS,
  VALID_WINDOW_OPTIONS_BEATS,
} from './pivotMatchEngine'
import { getHighScore, reportScore } from './pivotMatchHighScoreStorage'
import type { PivotMatchQuestion, PivotMatchResult, TrackTrainerData } from '../../shared/pivotMatchTypes'
import type { DrawnQuestion } from './pivotMatchEngine'
import type { Marker } from '../../../dj-ui/markers'
import CDJScreen from '../../../dj-ui/CDJScreen'
import { realDeck } from '../../shared/deckState'
import { T } from '../../../texts'
import { waveMarker, colors } from '../../../app/theme'
import Verdict from '../../shared/Verdict'
import { Notice } from '../../../app/Notice'
import { Button } from '../../../app/ui/Button'
import GameFrame, { Choices, Count, Status } from '../../shared/GameFrame'
import { useClock, useMarkKeys } from '../../shared/frameHooks'

const t = T.mixTrainer.game2PivotMatchGame
const frame = T.mixTrainer.frame

type Screen = 'menu' | 'loading' | 'playing' | 'reveal' | 'over'

// MARKER SEMANTICS (confirmed): three visually distinct concepts, same
// style on both pivots.
//   PIVOTS (A and B)   - green, dashed. Purely a "target structural point",
//                        no letters/badges (drawMarker never renders text).
//   USER SELECTION     - white, solid. The beat currently selected via
//                        click+drag, visible before AND after ENVIAR.
//   CORRECT ANSWER     - magenta, solid, extra glow. Only exists once
//                        `result` is set (i.e. after ENVIAR) - never shown
//                        while still selecting.
const PIVOT_COLOR = waveMarker.pivot
const USER_SELECTION_COLOR = waveMarker.position
const CORRECT_ANSWER_COLOR = waveMarker.ideal

interface PivotMatchGameProps {
  /** When false, the answer timer is paused (no countdown, no timeout/game
   * over) regardless of `screen` - used by MixTrainerApp to pause this game
   * while it's hidden behind the trainer menu or the other game, without
   * unmounting it (which would lose score/question/selection/session
   * settings). Defaults to true so pivot-match-poc.html (which doesn't
   * pass this prop) behaves exactly as before. */
  active?: boolean
}

export default function PivotMatchGame({ active = true }: PivotMatchGameProps) {
  const [screen, setScreen] = useState<Screen>('menu')
  const [menuError, setMenuError] = useState<string | null>(null)

  const [tracksData, setTracksData] = useState<Map<string, TrackTrainerData> | null>(null)
  const [realByTrack, setRealByTrack] = useState<Map<string, RealTrackWaveform> | null>(null)
  const [questions, setQuestions] = useState<PivotMatchQuestion[] | null>(null)

  const [question, setQuestion] = useState<PivotMatchQuestion | null>(null)
  const [score, setScore] = useState(0)
  const [timeLeft, setTimeLeft] = useState(DEFAULT_TIMER_SECONDS)
  const [highScore, setHighScore] = useState(0)
  const [finalScore, setFinalScore] = useState(0)
  const [result, setResult] = useState<PivotMatchResult | null>(null)
  const [timedOut, setTimedOut] = useState(false)
  const nextRef = useRef<HTMLButtonElement>(null)

  // The in-progress answer: a real beat time on Track A, updated by
  // click+drag, evaluated only when ENVIAR is pressed. null = nothing
  // selected yet this question.
  const [selectedBeatTimeSeconds, setSelectedBeatTimeSeconds] = useState<number | null>(null)

  // Session-only config, chosen in the menu before START - not persisted
  // (no localStorage requested for these two).
  const [timerSeconds, setTimerSeconds] = useState<number>(DEFAULT_TIMER_SECONDS)
  const [validWindowBeats, setValidWindowBeats] = useState<number>(DEFAULT_VALID_WINDOW_BEATS)

  // the question after this one, asked for while its answer is on screen
  const upcoming = useRef<Promise<DrawnQuestion<RealTrackWaveform> | null> | null>(null)
  const drawing = useRef(false)

  const stateRef = useRef({ question, tracksData, score, timerSeconds, validWindowBeats, selectedBeatTimeSeconds })
  stateRef.current = { question, tracksData, score, timerSeconds, validWindowBeats, selectedBeatTimeSeconds }

  useEffect(() => {
    setHighScore(getHighScore())
  }, [])

  useClock(screen === 'playing' && active, question, () => {
    setTimeLeft((left) => {
      const next = left - 0.1
      if (next <= 0) {
        setTimedOut(true)
        endGame()
        return 0
      }
      return next
    })
  })

  useEffect(() => {
    if (screen === 'reveal' || screen === 'over') nextRef.current?.focus()
  }, [screen])

  function endGame() {
    const s = stateRef.current
    const newHigh = reportScore(s.score)
    setFinalScore(s.score)
    setHighScore(newHigh)
    setScreen('over')
  }

  async function startGame() {
    setMenuError(null)
    setScreen('loading')

    const eligibleTracks = await loadEligibleTracks()
    if (eligibleTracks.length < 2) {
      setMenuError(T.mixTrainer.game2PivotMatchGame.noHaySuficientesTemasQue)
      setScreen('menu')
      return
    }

    // the light data of every track chooses the question; the waveforms, megabytes each, only for the two drawn
    const perTrack = await Promise.all(
      eligibleTracks.map(async (t) => {
        const [grid, pssi, beatGrid] = await Promise.all([loadQuadratureGrid(t.id), loadPssiBoundaries(t.id), loadBeatGrid(t.id)])
        return { id: t.id, bpm: t.bpm, grid, pssi, beatGrid }
      }),
    )

    const dataMap = new Map<string, TrackTrainerData>()
    for (const t of perTrack) {
      if (!t.grid || !t.pssi || !t.beatGrid) continue
      dataMap.set(t.id, { trackId: t.id, grid: t.grid, pssi: t.pssi.boundaries, beatGrid: t.beatGrid, bpm: t.bpm })
    }

    if (dataMap.size < 2) {
      setMenuError(T.mixTrainer.game2PivotMatchGame.noHaySuficientesTemasCon)
      setScreen('menu')
      return
    }

    const validQuestions = buildValidQuestions(Array.from(dataMap.values()))
    if (validQuestions.length === 0) {
      setMenuError(T.mixTrainer.game2PivotMatchGame.ningunParDeTemasGenero)
      setScreen('menu')
      return
    }

    const first = await drawPlayableQuestion(validQuestions, null, loadRealTrackWaveform)
    if (!first) {
      setMenuError(T.mixTrainer.game2PivotMatchGame.noSePudoGenerarUna)
      setScreen('menu')
      return
    }

    upcoming.current = null
    setRealByTrack(new Map())
    setTracksData(dataMap)
    show(first)
    setResult(null)
    setTimedOut(false)
    setSelectedBeatTimeSeconds(null)
    setScore(0)
    setTimeLeft(stateRef.current.timerSeconds)
    setScreen('playing')
  }

  function show(drawn: DrawnQuestion<RealTrackWaveform>) {
    const [a, b] = drawn.waveforms
    setRealByTrack((before) => new Map(before).set(drawn.question.trackAId, a).set(drawn.question.trackBId, b))
    setTracksData((before) => {
      if (!before) return before
      const next = new Map(before)
      for (const [id, real] of [[drawn.question.trackAId, a], [drawn.question.trackBId, b]] as const) {
        const data = next.get(id)
        if (data) next.set(id, { ...data, bpm: real.meta.bpm }) // the BPM the answer is judged with: the waveform's
      }
      return next
    })
    setQuestions(drawn.questions)
    setQuestion(drawn.question)
  }

  async function nextQuestion() {
    const s = stateRef.current
    if (!questions || !s.question || drawing.current) return
    drawing.current = true
    const next = await (upcoming.current ?? drawPlayableQuestion(questions, s.question, loadRealTrackWaveform))
    drawing.current = false
    upcoming.current = null
    if (!next) {
      endGame()
      return
    }
    show(next)
    setResult(null)
    setSelectedBeatTimeSeconds(null)
    setTimeLeft(s.timerSeconds)
    setScreen('playing')
  }

  // STEP A/B: click or drag on Track A's overview - snap to the nearest
  // real beat and store it as the in-progress selection. Never evaluates.
  function handleOverviewPointer(frac: number, _phase: 'down' | 'move' | 'up') {
    const s = stateRef.current
    if (screen !== 'playing' || !s.question || !s.tracksData) return
    const trackA = s.tracksData.get(s.question.trackAId)
    if (!trackA) return
    const durationA = trackA.grid.quadratures.length > 0 ? (trackA.grid.quadratures[trackA.grid.quadratures.length - 1]?.endSeconds ?? 0) : 0
    const rawTimeSeconds = frac * durationA
    const snapped = snapToNearestBeat(trackA.beatGrid, rawTimeSeconds)
    setSelectedBeatTimeSeconds(snapped)
  }

  // STEP D: ENVIAR - the only place a question is actually evaluated.
  function submitAnswer() {
    const s = stateRef.current
    if (!s.question || !s.tracksData || s.selectedBeatTimeSeconds == null) return
    const trackA = s.tracksData.get(s.question.trackAId)
    if (!trackA) return
    // selectedBeatTimeSeconds is already a real, snapped beat time - passing
    // it through classifyClick's snap step again is idempotent (nearest
    // beat to itself is itself), so the final answer is still always a real
    // beat, never a raw pointer position.
    const r = classifyClick(s.selectedBeatTimeSeconds, s.question.idealLaunch.timeSeconds, trackA.beatGrid, trackA.bpm)
    setResult(r)
    // GAME LOOP: pass/fail (continue vs the end) is decided by the
    // configurable tolerance window, NOT by the exact/±1 beat/±1 bar/wrong
    // bucket - that one only gives the points.
    if (!isWithinValidWindow(r.errorBeats, s.validWindowBeats)) {
      endGame()
      return
    }
    if (questions) upcoming.current = drawPlayableQuestion(questions, s.question, loadRealTrackWaveform)
    setScore((sc) => sc + r.points)
    setScreen('reveal')
  }

  /** One beat (or four bars) to the side of the mark; the first press starts from pivot A. */
  function stepSelection(direction: 1 | -1, big: boolean) {
    const s = stateRef.current
    const beats = s.question && s.tracksData?.get(s.question.trackAId)?.beatGrid
    if (!s.question || !beats) return
    const times = beats.beatTimesSeconds
    const from = snapToNearestBeat(beats, s.selectedBeatTimeSeconds ?? s.question.pivotA.timeSeconds)
    const at = times.indexOf(from)
    const to = s.selectedBeatTimeSeconds == null ? at : at + direction * (big ? 16 : 1)
    setSelectedBeatTimeSeconds(times[Math.max(0, Math.min(times.length - 1, to))] ?? from)
  }

  useMarkKeys(screen === 'playing' && active, stepSelection, submitAnswer)

  const lastResultValid = result ? isWithinValidWindow(result.errorBeats, validWindowBeats) : null
  const missedBy = result ? Math.round(Math.abs(result.errorBeats)) : 0
  const said = !result ? '' : missedBy > 0 ? t.lanzaste(missedBy, result.errorBeats < 0) : lastResultValid ? t.justoEnElPulso : t.menosDeUnPulso

  const trackAReal = question && realByTrack ? realByTrack.get(question.trackAId) : null
  const trackBReal = question && realByTrack ? realByTrack.get(question.trackBId) : null

  const deckA = question && trackAReal ? realDeck(trackAReal, tracksData?.get(question.trackAId)?.beatGrid.beatTimesSeconds, question.pivotA.timeSeconds) : null
  const deckB = question && trackBReal ? realDeck(trackBReal, tracksData?.get(question.trackBId)?.beatGrid.beatTimesSeconds, question.pivotB.timeSeconds) : null

  const markersA: Marker[] = question
    ? [
        { timeSeconds: question.pivotA.timeSeconds, label: '', color: PIVOT_COLOR },
        ...(selectedBeatTimeSeconds != null ? [{ timeSeconds: selectedBeatTimeSeconds, label: '', color: USER_SELECTION_COLOR, style: 'solid' as const }] : []),
        ...(result || timedOut ? [{ timeSeconds: question.idealLaunch.timeSeconds, label: '', color: CORRECT_ANSWER_COLOR, style: 'solid' as const, glow: 10 }] : []),
      ]
    : []

  const markersB: Marker[] = question ? [{ timeSeconds: question.pivotB.timeSeconds, label: '', color: PIVOT_COLOR }] : []

  if (screen === 'menu' || screen === 'loading') {
    return (
      <GameFrame title={t.calzarElPivot} width={620}>
        <div className="pha-game-card">
          {screen === 'loading' && <div style={{ color: colors.textDim, fontSize: 13 }}>{t.cargandoLosDosTemas}</div>}
          {screen === 'menu' && (
            <>
              <div style={{ fontSize: 13, color: colors.textDim, marginBottom: 20, lineHeight: 1.5 }}>{t.enQuePunto}</div>
              <Choices label={frame.tiempoParaContestar} options={TIMER_OPTIONS_SECONDS} value={timerSeconds} onChange={setTimerSeconds} format={(s) => frame.s(String(s))} />
              <Choices label={frame.margen} options={VALID_WINDOW_OPTIONS_BEATS} value={validWindowBeats} onChange={setValidWindowBeats} format={(b) => (b === 0 ? frame.exacto : frame.pulsos(b))} />
              {menuError && <Notice kind="error" style={{ fontSize: 12, marginBottom: 12 }}>{menuError}</Notice>}
              <div className="pha-game-start">
                <Button onClick={startGame} kind="primary">{frame.empezar}</Button>
                {highScore > 0 && <span className="pha-game-record">{frame.tuRecord(highScore)}</span>}
              </div>
            </>
          )}
        </div>
      </GameFrame>
    )
  }

  return (
    <GameFrame title={t.calzarElPivot} width={1500}>
      {question && deckA && deckB && (
        <>
          <Status time={timeLeft} total={timerSeconds} low={3}>
            <Count label={frame.puntos} value={screen === 'over' ? finalScore : score} data-points />
          </Status>

          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 20 }}>
            <div style={{ flex: '1 1 600px', minWidth: 0 }}>
              <CDJScreen deck={deckA} mode="threeBand" isMaster markers={markersA} minimal onOverviewPointer={screen === 'playing' ? handleOverviewPointer : undefined} />
            </div>
            <div style={{ flex: '1 1 600px', minWidth: 0 }}>
              <CDJScreen deck={deckB} mode="threeBand" isMaster={false} markers={markersB} minimal />
            </div>
          </div>

          {screen === 'playing' && (
            <div className="pha-game-result">
              <span style={{ fontWeight: 600, color: colors.textDim }}>{t.tocaLaVista}</span>
              <Button onClick={submitAnswer} disabled={selectedBeatTimeSeconds == null} kind="primary">{t.lanzarAca}</Button>
            </div>
          )}

          {screen === 'reveal' && result && (
            <div className="pha-game-result">
              <span role="status"><Verdict ok>{said} {t.masPuntos(result.points)}</Verdict></span>
              <Button ref={nextRef} onClick={nextQuestion} onKeyDown={(e) => { if (e.repeat) e.preventDefault() }} kind="primary">{frame.siguiente}</Button>
            </div>
          )}

          {screen === 'over' && (
            <div data-gameover>
              <div className="pha-game-result">
                <span role="status">
                  <Verdict ok={!timedOut && lastResultValid !== false}>
                    {timedOut ? t.seAcaboElTiempoMarca : result && !lastResultValid ? `${said} ${t.elMargenEra(validWindowBeats)}` : ''} {frame.terminasteCon(finalScore)}
                  </Verdict>
                </span>
                <Button ref={nextRef} onClick={startGame} onKeyDown={(e) => { if (e.repeat) e.preventDefault() }} kind="primary">{frame.otraVez}</Button>
                <Button onClick={() => setScreen('menu')}>{frame.cambiarOpciones}</Button>
              </div>
              {highScore > 0 && <div className="pha-game-record" style={{ textAlign: 'center', marginTop: 10 }}>{frame.tuRecord(highScore)}</div>}
            </div>
          )}
        </>
      )}
    </GameFrame>
  )
}
