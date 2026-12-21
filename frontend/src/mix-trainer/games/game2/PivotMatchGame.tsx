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
  generateQuestion,
  isWithinValidWindow,
  snapToNearestBeat,
  TIMER_OPTIONS_SECONDS,
  VALID_WINDOW_OPTIONS_BEATS,
} from './pivotMatchEngine'
import { getHighScore, reportScore } from './pivotMatchHighScoreStorage'
import type { PivotMatchQuestion, PivotMatchResult, TrackTrainerData } from '../../shared/pivotMatchTypes'
import type { Marker } from '../../../dj-ui/markers'
import CDJScreen from '../../../dj-ui/CDJScreen'
import { realDeck } from '../../shared/deckState'
import { T } from '../../../texts'

type Screen = 'menu' | 'loading' | 'playing' | 'reveal' | 'gameover'

// MARKER SEMANTICS (confirmed): three visually distinct concepts, same
// style on both pivots.
//   PIVOTS (A and B)   - green, dashed. Purely a "target structural point",
//                        no letters/badges (drawMarker never renders text).
//   USER SELECTION     - white, solid. The beat currently selected via
//                        click+drag, visible before AND after ENVIAR.
//   CORRECT ANSWER     - magenta, solid, extra glow. Only exists once
//                        `result` is set (i.e. after ENVIAR) - never shown
//                        while still selecting.
const PIVOT_COLOR = '#22ff66'
const USER_SELECTION_COLOR = '#ffffff'
const CORRECT_ANSWER_COLOR = '#ff36e0'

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

  // The in-progress answer: a real beat time on Track A, updated by
  // click+drag, evaluated only when ENVIAR is pressed. null = nothing
  // selected yet this question.
  const [selectedBeatTimeSeconds, setSelectedBeatTimeSeconds] = useState<number | null>(null)

  // Session-only config, chosen in the menu before START - not persisted
  // (no localStorage requested for these two).
  const [timerSeconds, setTimerSeconds] = useState<number>(DEFAULT_TIMER_SECONDS)
  const [validWindowBeats, setValidWindowBeats] = useState<number>(DEFAULT_VALID_WINDOW_BEATS)

  const stateRef = useRef({ question, tracksData, score, timerSeconds, validWindowBeats, selectedBeatTimeSeconds })
  stateRef.current = { question, tracksData, score, timerSeconds, validWindowBeats, selectedBeatTimeSeconds }

  useEffect(() => {
    setHighScore(getHighScore())
  }, [])

  useEffect(() => {
    if (screen !== 'playing' || !active) return
    const interval = setInterval(() => {
      setTimeLeft((t) => {
        const next = t - 0.1
        if (next <= 0) {
          endGame()
          return 0
        }
        return next
      })
    }, 100)
    return () => clearInterval(interval)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [screen, question, active])

  function endGame() {
    const s = stateRef.current
    const newHigh = reportScore(s.score)
    setFinalScore(s.score)
    setHighScore(newHigh)
    setScreen('gameover')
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

    const perTrack = await Promise.all(
      eligibleTracks.map(async (t) => {
        const [real, grid, pssi, beatGrid] = await Promise.all([
          loadRealTrackWaveform(t.id),
          loadQuadratureGrid(t.id),
          loadPssiBoundaries(t.id),
          loadBeatGrid(t.id),
        ])
        return { id: t.id, real, grid, pssi, beatGrid }
      }),
    )

    const realMap = new Map<string, RealTrackWaveform>()
    const dataMap = new Map<string, TrackTrainerData>()
    for (const t of perTrack) {
      if (!t.real || !t.grid || !t.pssi || !t.beatGrid) continue
      realMap.set(t.id, t.real)
      dataMap.set(t.id, { trackId: t.id, grid: t.grid, pssi: t.pssi.boundaries, beatGrid: t.beatGrid, bpm: t.real.meta.bpm })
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

    const firstQuestion = generateQuestion(validQuestions, null)
    if (!firstQuestion) {
      setMenuError(T.mixTrainer.game2PivotMatchGame.noSePudoGenerarUna)
      setScreen('menu')
      return
    }

    setRealByTrack(realMap)
    setTracksData(dataMap)
    setQuestions(validQuestions)
    setQuestion(firstQuestion)
    setResult(null)
    setSelectedBeatTimeSeconds(null)
    setScore(0)
    setTimeLeft(stateRef.current.timerSeconds)
    setScreen('playing')
  }

  function nextQuestion() {
    const s = stateRef.current
    if (!questions || !s.question) return
    const next = generateQuestion(questions, s.question)
    if (!next) {
      endGame()
      return
    }
    setQuestion(next)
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
    // GAME LOOP: pass/fail (continue vs GAME OVER) is decided by the
    // configurable tolerance window, NOT by the exact/±1 beat/±1 bar/wrong
    // feedback bucket - those stay purely for display.
    if (isWithinValidWindow(r.errorBeats, s.validWindowBeats)) setScore((sc) => sc + r.points)
    setScreen('reveal')
  }

  const lastResultValid = result ? isWithinValidWindow(result.errorBeats, validWindowBeats) : null

  const trackAReal = question && realByTrack ? realByTrack.get(question.trackAId) : null
  const trackBReal = question && realByTrack ? realByTrack.get(question.trackBId) : null

  const deckA = question && trackAReal ? realDeck(trackAReal, tracksData?.get(question.trackAId)?.beatGrid.beatTimesSeconds, question.pivotA.timeSeconds) : null
  const deckB = question && trackBReal ? realDeck(trackBReal, tracksData?.get(question.trackBId)?.beatGrid.beatTimesSeconds, question.pivotB.timeSeconds) : null

  const markersA: Marker[] = question
    ? [
        { timeSeconds: question.pivotA.timeSeconds, label: '', color: PIVOT_COLOR },
        ...(selectedBeatTimeSeconds != null ? [{ timeSeconds: selectedBeatTimeSeconds, label: '', color: USER_SELECTION_COLOR, style: 'solid' as const }] : []),
        ...(result ? [{ timeSeconds: question.idealLaunch.timeSeconds, label: '', color: CORRECT_ANSWER_COLOR, style: 'solid' as const, glow: 10 }] : []),
      ]
    : []

  const markersB: Marker[] = question ? [{ timeSeconds: question.pivotB.timeSeconds, label: '', color: PIVOT_COLOR }] : []

  const BUCKET_LABEL: Record<string, string> = { exact: 'EXACT', oneBeat: T.mixTrainer.game2PivotMatchGame.t1Beat, oneBar: T.mixTrainer.game2PivotMatchGame.t1Bar, wrong: 'WRONG' }
  const BUCKET_COLOR: Record<string, string> = { exact: 'oklch(0.68 0.10 150)', oneBeat: '#8bd450', oneBar: '#ffd166', wrong: 'oklch(0.72 0.12 25)' }

  return (
    <div style={{ minHeight: '100vh', background: 'oklch(0.16 0.012 250)', fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: 'oklch(0.95 0.006 60)', padding: '28px 24px 40px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 1500, margin: '0 auto' }}>
        <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>{T.mixTrainer.game2PivotMatchGame.calzarElPivot}</div>
        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 20 }}>
          {T.mixTrainer.game2PivotMatchGame.autosyncActivadoEnQuePunto}
        </div>

        {screen === 'menu' && (
          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 24, maxWidth: 640 }}>
            <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 16 }}>
              {T.mixTrainer.game2PivotMatchGame.record}<strong style={{ color: 'oklch(0.60 0.135 280)' }}>{highScore}</strong>
            </div>

            <div style={{ marginBottom: 18 }}>
              <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 6 }}>{T.mixTrainer.game2PivotMatchGame.tiempoParaResponder}</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {TIMER_OPTIONS_SECONDS.map((secs) => (
                  <button
                    key={secs}
                    onClick={() => setTimerSeconds(secs)}
                    style={{
                      flex: '1 1 80px',
                      padding: '10px 8px',
                      borderRadius: 4,
                      border: '1px solid ' + (timerSeconds === secs ? 'oklch(0.60 0.135 280)' : 'oklch(0.36 0.016 250)'),
                      background: timerSeconds === secs ? 'oklch(0.60 0.135 280)' : 'oklch(0.23 0.014 250)',
                      color: timerSeconds === secs ? '#fff' : 'oklch(0.68 0.01 250)',
                      fontWeight: 700,
                      fontSize: 12,
                      letterSpacing: 0.5,
                      cursor: 'pointer',
                    }}
                  >
                    {T.mixTrainer.game2PivotMatchGame.s2(secs)}
                  </button>
                ))}
              </div>
            </div>

            <div style={{ marginBottom: 18 }}>
              <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 6 }}>{T.mixTrainer.game2PivotMatchGame.toleranciaVentanaValida}</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {VALID_WINDOW_OPTIONS_BEATS.map((beats) => (
                  <button
                    key={beats}
                    onClick={() => setValidWindowBeats(beats)}
                    style={{
                      flex: '1 1 80px',
                      padding: '10px 8px',
                      borderRadius: 4,
                      border: '1px solid ' + (validWindowBeats === beats ? 'oklch(0.60 0.135 280)' : 'oklch(0.36 0.016 250)'),
                      background: validWindowBeats === beats ? 'oklch(0.60 0.135 280)' : 'oklch(0.23 0.014 250)',
                      color: validWindowBeats === beats ? '#fff' : 'oklch(0.68 0.01 250)',
                      fontWeight: 700,
                      fontSize: 12,
                      letterSpacing: 0.5,
                      cursor: 'pointer',
                    }}
                  >
                    {T.mixTrainer.game2PivotMatchGame.pulso(beats)}
                  </button>
                ))}
              </div>
              <div style={{ fontSize: 11, color: 'oklch(0.52 0.012 250)', marginTop: 8 }}>{T.mixTrainer.game2PivotMatchGame.respuestaValidaSiErrorBeat(validWindowBeats)}</div>
            </div>

            {menuError && <div style={{ color: 'oklch(0.72 0.12 25)', fontSize: 12, marginBottom: 12 }}>{menuError}</div>}
            <button
              onClick={startGame}
              style={{ background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '12px 24px', borderRadius: 6, cursor: 'pointer', letterSpacing: 0.5 }}
            >
              {T.mixTrainer.game2PivotMatchGame.empezar}
            </button>
          </div>
        )}

        {screen === 'loading' && <div style={{ color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game2PivotMatchGame.cargandoLosDosTemas}</div>}

        {(screen === 'playing' || screen === 'reveal') && question && deckA && deckB && (
          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 18 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
                {T.mixTrainer.game2PivotMatchGame.puntos2}<strong style={{ color: 'oklch(0.95 0.006 60)', fontSize: 16 }}>{score}</strong>
              </div>
              {screen === 'playing' && (
                <div style={{ fontFamily: '"JetBrains Mono",ui-monospace,Consolas,monospace', fontSize: 22, fontWeight: 700, color: timeLeft <= 3 ? 'oklch(0.72 0.12 25)' : 'oklch(0.60 0.135 280)' }}>
                  {T.mixTrainer.game2PivotMatchGame.s(timeLeft.toFixed(1))}
                </div>
              )}
              {screen === 'reveal' && result && (
                <div style={{ fontSize: 16, fontWeight: 700, color: BUCKET_COLOR[result.bucket] }}>
                  {BUCKET_LABEL[result.bucket]} ({result.errorBeats >= 0 ? '+' : ''}
                  {result.errorBeats.toFixed(2)}{T.mixTrainer.game2PivotMatchGame.beats}{result.points}
                  <span style={{ marginLeft: 10, fontSize: 12, color: lastResultValid ? 'oklch(0.68 0.10 150)' : 'oklch(0.72 0.12 25)' }}>
                    {lastResultValid ? T.mixTrainer.game2PivotMatchGame.validoBeat(validWindowBeats) : T.mixTrainer.game2PivotMatchGame.fueraDeToleranciaBeat(validWindowBeats)}
                  </span>
                </div>
              )}
            </div>
            {screen === 'playing' && (
              <div style={{ height: 4, background: 'oklch(0.23 0.014 250)', borderRadius: 2, marginBottom: 16, overflow: 'hidden' }}>
                <div style={{ height: '100%', width: `${Math.max(0, (timeLeft / timerSeconds) * 100)}%`, background: timeLeft <= 3 ? 'oklch(0.72 0.12 25)' : 'oklch(0.60 0.135 280)', transition: 'width 0.1s linear' }} />
              </div>
            )}

            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 16 }}>
              <div style={{ flex: '1 1 640px' }}>
                <CDJScreen deck={deckA} mode="threeBand" isMaster markers={markersA} minimal onOverviewPointer={screen === 'playing' ? handleOverviewPointer : undefined} />
              </div>
              <div style={{ flex: '1 1 640px' }}>
                <CDJScreen deck={deckB} mode="threeBand" isMaster={false} markers={markersB} minimal />
              </div>
            </div>

            {screen === 'playing' && (
              <div style={{ textAlign: 'center' }}>
                <div style={{ fontSize: 13, color: 'oklch(0.68 0.01 250)', marginBottom: 12 }}>
                  {T.mixTrainer.game2PivotMatchGame.haceClicOArrastraSobre}
                </div>
                <button
                  onClick={submitAnswer}
                  disabled={selectedBeatTimeSeconds == null}
                  style={{
                    background: selectedBeatTimeSeconds == null ? 'oklch(0.23 0.014 250)' : 'oklch(0.60 0.135 280)',
                    border: 'none',
                    color: selectedBeatTimeSeconds == null ? 'oklch(0.52 0.012 250)' : '#fff',
                    fontWeight: 700,
                    fontSize: 13,
                    padding: '10px 24px',
                    borderRadius: 4,
                    cursor: selectedBeatTimeSeconds == null ? 'not-allowed' : 'pointer',
                  }}
                >
                  {T.mixTrainer.game2PivotMatchGame.enviar}
                </button>
              </div>
            )}

            {screen === 'reveal' && (
              <div style={{ textAlign: 'center' }}>
                <button
                  onClick={lastResultValid === false ? endGame : nextQuestion}
                  style={{ background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '10px 24px', borderRadius: 6, cursor: 'pointer' }}
                >
                  {lastResultValid === false ? T.mixTrainer.game2PivotMatchGame.verResultadoFinal : T.mixTrainer.game2PivotMatchGame.siguiente}
                </button>
              </div>
            )}
          </div>
        )}

        {screen === 'gameover' && (
          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 24, textAlign: 'center' }}>
            <div style={{ fontSize: 18, fontWeight: 700, color: 'oklch(0.72 0.12 25)', marginBottom: 16 }}>{T.mixTrainer.game2PivotMatchGame.finDelJuego}</div>
            <div style={{ fontSize: 13, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game2PivotMatchGame.puntos}</div>
            <div style={{ fontSize: 36, fontWeight: 700, marginBottom: 12 }}>{finalScore}</div>
            <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
              {T.mixTrainer.game2PivotMatchGame.record}<strong style={{ color: 'oklch(0.60 0.135 280)' }}>{highScore}</strong>
            </div>
            <div style={{ marginTop: 20, display: 'flex', gap: 10, justifyContent: 'center' }}>
              <button
                onClick={startGame}
                style={{ background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game2PivotMatchGame.reintentar}
              </button>
              <button
                onClick={() => setScreen('menu')}
                style={{ background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.36 0.016 250)', color: 'oklch(0.95 0.006 60)', fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game2PivotMatchGame.menu}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
