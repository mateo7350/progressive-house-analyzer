// GAME 1: QUADRATURE COUNT - main UI. Orchestrates loading real data
// (waveform + quadrature grid + PSSI boundaries), drives the game loop via
// quadratureCountEngine.ts, and renders the CDJ-trainer-styled screen.
import { artistLabel } from '../../../app/trackLabel'
import { useEffect, useRef, useState } from 'react'
import { loadRealTrackWaveform, type RealTrackWaveform } from '../../../data/realWaveformData'
import { loadEligibleTracks, loadPssiBoundaries, loadQuadratureGrid, pickRandom, type EligibleTrack } from '../../shared/gameData'
import { checkAnswer, generateQuestion, TIMER_SECONDS } from './quadratureCountEngine'
import { getHighScore, reportScore } from './highScoreStorage'
import type { Difficulty, PssiBoundaries, Question, QuadratureGrid } from '../../shared/types'
import type { Marker } from '../../../dj-ui/markers'
import CDJScreen from '../../../dj-ui/CDJScreen'
import { realDeck } from '../../shared/deckState'
import { loadBeatGrid } from '../../shared/beatGridData'
import { DIFFICULTIES } from '../../shared/types'
import { T } from '../../../texts'

const DIFFICULTY_LABELS: Record<Difficulty, string> = { easy: T.mixTrainer.game1QuadratureCountGame.facil, medium: T.mixTrainer.game1QuadratureCountGame.media, hard: T.mixTrainer.game1QuadratureCountGame.dificil, extreme: T.mixTrainer.game1QuadratureCountGame.extrema }
const DIFFICULTY_NEEDS_PSSI: Record<Difficulty, boolean> = { easy: true, medium: true, hard: false, extreme: false }

type Screen = 'menu' | 'loading' | 'playing' | 'gameover'

// Chosen to NOT repeat any color already used elsewhere on the CDJ screen
// (deck accents, BPM/MASTER orange, 3-band waveform blue/orange/white):
// cyan for A, a saturated red-orange for B - distinct hues, high mutual
// contrast, and distinct from the waveform's own softer blue/orange.
const MARKER_A_COLOR = '#00e5ff'
const MARKER_B_COLOR = '#ff3d1f'

interface QuadratureCountGameProps {
  /** When false, the answer timer is paused (no countdown, no timeout/game
   * over) regardless of `screen` - used by MixTrainerApp to pause this game
   * while it's hidden behind the trainer menu or the other game, without
   * unmounting it (which would lose score/question/difficulty state).
   * Defaults to true so quadrature-count-poc.html (which doesn't pass this
   * prop) behaves exactly as before. */
  active?: boolean
}

export default function QuadratureCountGame({ active = true }: QuadratureCountGameProps) {
  const [screen, setScreen] = useState<Screen>('menu')
  // Live pool from the Track Registry (real Rekordbox import + ANLZ +
  // analysis READY) - never a hardcoded list. null while loading, [] is a
  // valid "nothing eligible yet" result.
  const [eligibleTracks, setEligibleTracks] = useState<EligibleTrack[] | null>(null)
  // Randomized so the same track doesn't always land here by default -
  // players can still change it via the dropdown below. Empty until the
  // eligible pool loads.
  const [trackId, setTrackId] = useState('')
  const [difficulty, setDifficulty] = useState<Difficulty>('hard')
  const [menuError, setMenuError] = useState<string | null>(null)

  useEffect(() => {
    void loadEligibleTracks().then((tracks) => {
      setEligibleTracks(tracks)
      if (tracks.length > 0) setTrackId((current) => current || pickRandom(tracks).id)
    })
  }, [])

  const [real, setReal] = useState<RealTrackWaveform | null>(null)
  const [grid, setGrid] = useState<QuadratureGrid | null>(null)
  const [beatTimes, setBeatTimes] = useState<number[]>([])
  const [pssi, setPssi] = useState<PssiBoundaries | null>(null)

  const [question, setQuestion] = useState<Question | null>(null)
  const [score, setScore] = useState(0)
  const [input, setInput] = useState('')
  const [timeLeft, setTimeLeft] = useState(TIMER_SECONDS)
  const [highScore, setHighScore] = useState(0)
  const [finalScore, setFinalScore] = useState(0)

  const inputRef = useRef<HTMLInputElement>(null)
  const stateRef = useRef({ question, real, grid, pssi, trackId, difficulty, score })
  stateRef.current = { question, real, grid, pssi, trackId, difficulty, score }

  useEffect(() => {
    setHighScore(getHighScore(difficulty))
  }, [difficulty])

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

  useEffect(() => {
    if (screen === 'playing') inputRef.current?.focus()
  }, [screen, question])

  function endGame() {
    const s = stateRef.current
    const newHigh = reportScore(s.difficulty, s.score)
    setFinalScore(s.score)
    setHighScore(newHigh)
    setScreen('gameover')
  }

  async function startGame() {
    setMenuError(null)
    setScreen('loading')
    const [realData, gridData, pssiData, beatGridData] = await Promise.all([
      loadRealTrackWaveform(trackId),
      loadQuadratureGrid(trackId),
      DIFFICULTY_NEEDS_PSSI[difficulty] ? loadPssiBoundaries(trackId) : Promise.resolve(null),
      loadBeatGrid(trackId),
    ])
    if (!realData || !gridData) {
      setMenuError(T.mixTrainer.game1QuadratureCountGame.noSePudoCargarLa)
      setScreen('menu')
      return
    }
    if (DIFFICULTY_NEEDS_PSSI[difficulty] && (!pssiData || pssiData.boundaries.length === 0)) {
      setMenuError(T.mixTrainer.game1QuadratureCountGame.esteTemaNoTieneFrases)
      setScreen('menu')
      return
    }
    const firstQuestion = generateQuestion(trackId, difficulty, gridData, pssiData, null)
    if (!firstQuestion) {
      setMenuError(T.mixTrainer.game1QuadratureCountGame.noHaySuficientesPuntosValidos)
      setScreen('menu')
      return
    }
    setReal(realData)
    setBeatTimes(beatGridData?.beatTimesSeconds ?? [])
    setGrid(gridData)
    setPssi(pssiData)
    setQuestion(firstQuestion)
    setScore(0)
    setInput('')
    setTimeLeft(TIMER_SECONDS)
    setScreen('playing')
  }

  function submitAnswer() {
    const s = stateRef.current
    if (!s.question || !s.grid) return
    if (checkAnswer(s.question, input)) {
      const nextScore = s.score + 1
      setScore(nextScore)
      const next = generateQuestion(s.trackId, s.difficulty, s.grid, s.pssi, s.question)
      if (!next) {
        endGame()
        return
      }
      setQuestion(next)
      setInput('')
      setTimeLeft(TIMER_SECONDS)
    } else {
      endGame()
    }
  }

  function onInputKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') submitAnswer()
  }

  const markers: Marker[] =
    question && real
      ? [
          { timeSeconds: question.a.timeSeconds, label: 'A', sublabel: question.a.label, color: MARKER_A_COLOR },
          { timeSeconds: question.b.timeSeconds, label: 'B', sublabel: question.b.label, color: MARKER_B_COLOR },
        ]
      : []

  const deck = real && realDeck(real, beatTimes, question ? question.a.timeSeconds : 0)

  return (
    <div style={{ minHeight: '100vh', background: 'oklch(0.16 0.012 250)', fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: 'oklch(0.95 0.006 60)', padding: '28px 24px 40px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 900, margin: '0 auto' }}>
        <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>{T.mixTrainer.game1QuadratureCountGame.contarCuadraturas}</div>
        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 20 }}>
          {T.mixTrainer.game1QuadratureCountGame.cuantasCuadraturasHayEntreA}
        </div>

        {screen === 'menu' && (
          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 24 }}>
            <div style={{ marginBottom: 18 }}>
              <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 6 }}>{T.mixTrainer.game1QuadratureCountGame.tema}</div>
              {eligibleTracks === null && <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game1QuadratureCountGame.cargandoTemas}</div>}
              {eligibleTracks !== null && eligibleTracks.length === 0 && (
                <div style={{ fontSize: 12, color: 'oklch(0.72 0.12 25)' }}>
                  {T.mixTrainer.game1QuadratureCountGame.noHayTemasQueSirvan}
                </div>
              )}
              {eligibleTracks !== null && eligibleTracks.length > 0 && (
                <select
                  value={trackId}
                  onChange={(e) => setTrackId(e.target.value)}
                  style={{ background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.36 0.016 250)', color: 'oklch(0.95 0.006 60)', fontSize: 13, padding: '8px 10px', borderRadius: 6, width: '100%' }}
                >
                  {eligibleTracks.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name} — {artistLabel(t.artist)}
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div style={{ marginBottom: 18 }}>
              <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 6 }}>{T.mixTrainer.game1QuadratureCountGame.dificultad}</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {DIFFICULTIES.map((d) => (
                  <button
                    key={d}
                    onClick={() => setDifficulty(d)}
                    style={{
                      flex: '1 1 100px',
                      padding: '10px 8px',
                      borderRadius: 4,
                      border: '1px solid ' + (difficulty === d ? 'oklch(0.60 0.135 280)' : 'oklch(0.36 0.016 250)'),
                      background: difficulty === d ? 'oklch(0.60 0.135 280)' : 'oklch(0.23 0.014 250)',
                      color: difficulty === d ? '#fff' : 'oklch(0.68 0.01 250)',
                      fontWeight: 700,
                      fontSize: 12,
                      letterSpacing: 0.5,
                      cursor: 'pointer',
                    }}
                  >
                    {DIFFICULTY_LABELS[d]}
                  </button>
                ))}
              </div>
              <div style={{ fontSize: 11, color: 'oklch(0.52 0.012 250)', marginTop: 8 }}>
                {T.mixTrainer.game1QuadratureCountGame.record}{DIFFICULTY_LABELS[difficulty]}): <strong style={{ color: 'oklch(0.60 0.135 280)' }}>{highScore}</strong>
              </div>
            </div>

            {menuError && <div style={{ color: 'oklch(0.72 0.12 25)', fontSize: 12, marginBottom: 12 }}>{menuError}</div>}

            <button
              onClick={startGame}
              disabled={!trackId}
              style={
                trackId
                  ? { background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '12px 24px', borderRadius: 6, cursor: 'pointer', letterSpacing: 0.5 }
                  : { background: 'oklch(0.30 0.02 250)', border: 'none', color: 'oklch(0.55 0.01 250)', fontWeight: 700, fontSize: 13, padding: '12px 24px', borderRadius: 6, cursor: 'default', letterSpacing: 0.5 }
              }
            >
              {T.mixTrainer.game1QuadratureCountGame.empezar}
            </button>
          </div>
        )}

        {screen === 'loading' && <div style={{ color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game1QuadratureCountGame.cargandoElTema}</div>}

        {screen === 'playing' && question && real && deck && (
          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 18 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
                {T.mixTrainer.game1QuadratureCountGame.puntos2}<strong style={{ color: 'oklch(0.95 0.006 60)', fontSize: 16 }}>{score}</strong>
              </div>
              <div style={{ fontFamily: '"JetBrains Mono",ui-monospace,Consolas,monospace', fontSize: 22, fontWeight: 700, color: timeLeft <= 3 ? 'oklch(0.72 0.12 25)' : 'oklch(0.60 0.135 280)' }}>
                {T.mixTrainer.game1QuadratureCountGame.s(timeLeft.toFixed(1))}
              </div>
            </div>
            <div style={{ height: 4, background: 'oklch(0.23 0.014 250)', borderRadius: 2, marginBottom: 16, overflow: 'hidden' }}>
              <div style={{ height: '100%', width: `${Math.max(0, (timeLeft / TIMER_SECONDS) * 100)}%`, background: timeLeft <= 3 ? 'oklch(0.72 0.12 25)' : 'oklch(0.60 0.135 280)', transition: 'width 0.1s linear' }} />
            </div>

            <div style={{ marginBottom: 16 }}>
              <CDJScreen deck={deck} mode="threeBand" isMaster markers={markers} minimal />
            </div>

            <div style={{ textAlign: 'center', fontSize: 15, marginBottom: 14 }}>{T.mixTrainer.game1QuadratureCountGame.cuantasCuadraturasHayEntreA}</div>

            <div style={{ display: 'flex', justifyContent: 'center', gap: 10 }}>
              <input
                ref={inputRef}
                type="text"
                inputMode="numeric"
                pattern="[0-9]*"
                value={input}
                onChange={(e) => setInput(e.target.value.replace(/[^0-9]/g, ''))}
                onKeyDown={onInputKeyDown}
                style={{ width: 100, fontSize: 22, textAlign: 'center', background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.36 0.016 250)', color: '#fff', borderRadius: 6, padding: '8px 0', fontFamily: '"JetBrains Mono",ui-monospace,Consolas,monospace' }}
              />
              <button
                onClick={submitAnswer}
                style={{ background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '0 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game1QuadratureCountGame.enter}
              </button>
            </div>
          </div>
        )}

        {screen === 'gameover' && (
          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 24, textAlign: 'center' }}>
            <div style={{ fontSize: 18, fontWeight: 700, color: 'oklch(0.72 0.12 25)', marginBottom: 16 }}>{T.mixTrainer.game1QuadratureCountGame.finDelJuego}</div>
            <div style={{ fontSize: 13, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game1QuadratureCountGame.puntos}</div>
            <div style={{ fontSize: 36, fontWeight: 700, marginBottom: 12 }}>{finalScore}</div>
            <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
              {T.mixTrainer.game1QuadratureCountGame.record}{DIFFICULTY_LABELS[difficulty]}): <strong style={{ color: 'oklch(0.60 0.135 280)' }}>{highScore}</strong>
            </div>
            <div style={{ marginTop: 20, display: 'flex', gap: 10, justifyContent: 'center' }}>
              <button
                onClick={startGame}
                style={{ background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game1QuadratureCountGame.reintentar}
              </button>
              <button
                onClick={() => setScreen('menu')}
                style={{ background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.36 0.016 250)', color: 'oklch(0.95 0.006 60)', fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game1QuadratureCountGame.menu}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
