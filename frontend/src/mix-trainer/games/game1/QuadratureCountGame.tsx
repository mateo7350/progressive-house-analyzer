// GAME 1: QUADRATURE COUNT - main UI. Orchestrates loading real data
// (waveform + quadrature grid + PSSI boundaries), drives the game loop via
// quadratureCountEngine.ts, and renders the CDJ-trainer-styled screen.
import { useEffect, useRef, useState } from 'react'
import { loadRealTrackWaveform, type RealTrackWaveform } from '../../../data/realWaveformData'
import { loadPssiBoundaries, loadQuadratureGrid, TRAINER_TRACKS } from '../../shared/gameData'
import { checkAnswer, generateQuestion, TIMER_SECONDS } from './quadratureCountEngine'
import { getHighScore, reportScore } from './highScoreStorage'
import type { Difficulty, PssiBoundaries, Question, QuadratureGrid } from '../../shared/types'
import type { Marker } from '../../../dj-ui/markers'
import CDJScreen from '../../../dj-ui/CDJScreen'
import { TRACKS, makeDeckState } from '../../../dj-ui/mockData'
import { DIFFICULTIES } from '../../shared/types'

const DIFFICULTY_LABELS: Record<Difficulty, string> = { easy: 'EASY', medium: 'MEDIUM', hard: 'HARD', extreme: 'EXTREME' }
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
  const [trackId, setTrackId] = useState(TRAINER_TRACKS[0].id)
  const [difficulty, setDifficulty] = useState<Difficulty>('hard')
  const [menuError, setMenuError] = useState<string | null>(null)

  const [real, setReal] = useState<RealTrackWaveform | null>(null)
  const [grid, setGrid] = useState<QuadratureGrid | null>(null)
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
    const [realData, gridData, pssiData] = await Promise.all([
      loadRealTrackWaveform(trackId),
      loadQuadratureGrid(trackId),
      DIFFICULTY_NEEDS_PSSI[difficulty] ? loadPssiBoundaries(trackId) : Promise.resolve(null),
    ])
    if (!realData || !gridData) {
      setMenuError('No se pudo cargar el waveform/grid real de este track.')
      setScreen('menu')
      return
    }
    if (DIFFICULTY_NEEDS_PSSI[difficulty] && (!pssiData || pssiData.boundaries.length === 0)) {
      setMenuError('Este track no tiene boundaries PSSI válidos para EASY/MEDIUM.')
      setScreen('menu')
      return
    }
    const firstQuestion = generateQuestion(trackId, difficulty, gridData, pssiData, null)
    if (!firstQuestion) {
      setMenuError('No hay suficientes puntos válidos para generar preguntas en esta dificultad.')
      setScreen('menu')
      return
    }
    setReal(realData)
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

  const deck =
    real &&
    (() => {
      const trackIndex = Math.max(0, TRACKS.findIndex((t) => t.id === trackId))
      const base = makeDeckState(trackIndex, 'threeBand', 0)
      return {
        ...base,
        real,
        trackName: real.meta.title,
        artist: real.meta.artist,
        bpm: real.meta.bpm,
        key: real.meta.key,
        durationSeconds: real.meta.durationSeconds,
        currentTime: question ? question.a.timeSeconds : 0,
      }
    })()

  return (
    <div style={{ minHeight: '100vh', background: '#0d0e11', fontFamily: 'Helvetica,Arial,sans-serif', color: '#e8e8ea', padding: '28px 24px 40px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 900, margin: '0 auto' }}>
        <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>QUADRATURE COUNT</div>
        <div style={{ fontSize: 12, color: '#8b8f97', marginBottom: 20 }}>
          Mix Trainer — Game 1. ¿Cuántas cuadraturas hay entre A y B?
        </div>

        {screen === 'menu' && (
          <div style={{ background: '#171c26', border: '1px solid #2a3242', borderRadius: 6, padding: 24 }}>
            <div style={{ marginBottom: 18 }}>
              <div style={{ fontSize: 11, color: '#8b8f97', letterSpacing: 1, marginBottom: 6 }}>TRACK</div>
              <select
                value={trackId}
                onChange={(e) => setTrackId(e.target.value)}
                style={{ background: '#24262b', border: '1px solid #3a3d44', color: '#d9dadd', fontSize: 13, padding: '8px 10px', borderRadius: 3, width: '100%' }}
              >
                {TRAINER_TRACKS.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.label}
                  </option>
                ))}
              </select>
            </div>

            <div style={{ marginBottom: 18 }}>
              <div style={{ fontSize: 11, color: '#8b8f97', letterSpacing: 1, marginBottom: 6 }}>DIFFICULTY</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {DIFFICULTIES.map((d) => (
                  <button
                    key={d}
                    onClick={() => setDifficulty(d)}
                    style={{
                      flex: '1 1 100px',
                      padding: '10px 8px',
                      borderRadius: 4,
                      border: '1px solid ' + (difficulty === d ? '#3b7fd9' : '#3a3d44'),
                      background: difficulty === d ? '#3b7fd9' : '#24262b',
                      color: difficulty === d ? '#fff' : '#c7c9cd',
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
              <div style={{ fontSize: 11, color: '#6d7177', marginTop: 8 }}>
                High score ({DIFFICULTY_LABELS[difficulty]}): <strong style={{ color: '#ff8c1a' }}>{highScore}</strong>
              </div>
            </div>

            {menuError && <div style={{ color: '#ff6666', fontSize: 12, marginBottom: 12 }}>{menuError}</div>}

            <button
              onClick={startGame}
              style={{ background: '#3b7fd9', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '12px 24px', borderRadius: 4, cursor: 'pointer', letterSpacing: 0.5 }}
            >
              START
            </button>
          </div>
        )}

        {screen === 'loading' && <div style={{ color: '#8b8f97' }}>Cargando datos reales del track...</div>}

        {screen === 'playing' && question && real && deck && (
          <div style={{ background: '#171c26', border: '1px solid #2a3242', borderRadius: 6, padding: 18 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div style={{ fontSize: 12, color: '#8b8f97' }}>
                SCORE <strong style={{ color: '#e8e8ea', fontSize: 16 }}>{score}</strong>
              </div>
              <div style={{ fontFamily: 'ui-monospace,"SF Mono","Courier New",monospace', fontSize: 22, fontWeight: 700, color: timeLeft <= 3 ? '#ff5c5c' : '#ff8c1a' }}>
                {timeLeft.toFixed(1)}s
              </div>
            </div>
            <div style={{ height: 4, background: '#24262b', borderRadius: 2, marginBottom: 16, overflow: 'hidden' }}>
              <div style={{ height: '100%', width: `${Math.max(0, (timeLeft / TIMER_SECONDS) * 100)}%`, background: timeLeft <= 3 ? '#ff5c5c' : '#3b7fd9', transition: 'width 0.1s linear' }} />
            </div>

            <div style={{ marginBottom: 16 }}>
              <CDJScreen deck={deck} mode="threeBand" isMaster markers={markers} minimal />
            </div>

            <div style={{ textAlign: 'center', fontSize: 15, marginBottom: 14 }}>¿Cuántas cuadraturas hay entre A y B?</div>

            <div style={{ display: 'flex', justifyContent: 'center', gap: 10 }}>
              <input
                ref={inputRef}
                type="text"
                inputMode="numeric"
                pattern="[0-9]*"
                value={input}
                onChange={(e) => setInput(e.target.value.replace(/[^0-9]/g, ''))}
                onKeyDown={onInputKeyDown}
                style={{ width: 100, fontSize: 22, textAlign: 'center', background: '#24262b', border: '1px solid #3a3d44', color: '#fff', borderRadius: 4, padding: '8px 0', fontFamily: 'ui-monospace,"SF Mono","Courier New",monospace' }}
              />
              <button
                onClick={submitAnswer}
                style={{ background: '#3b7fd9', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '0 20px', borderRadius: 4, cursor: 'pointer' }}
              >
                ENTER
              </button>
            </div>
          </div>
        )}

        {screen === 'gameover' && (
          <div style={{ background: '#171c26', border: '1px solid #2a3242', borderRadius: 6, padding: 24, textAlign: 'center' }}>
            <div style={{ fontSize: 18, fontWeight: 700, color: '#ff5c5c', marginBottom: 16 }}>GAME OVER</div>
            <div style={{ fontSize: 13, color: '#8b8f97' }}>SCORE</div>
            <div style={{ fontSize: 36, fontWeight: 700, marginBottom: 12 }}>{finalScore}</div>
            <div style={{ fontSize: 12, color: '#8b8f97' }}>
              High score ({DIFFICULTY_LABELS[difficulty]}): <strong style={{ color: '#ff8c1a' }}>{highScore}</strong>
            </div>
            <div style={{ marginTop: 20, display: 'flex', gap: 10, justifyContent: 'center' }}>
              <button
                onClick={startGame}
                style={{ background: '#3b7fd9', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 4, cursor: 'pointer' }}
              >
                RETRY
              </button>
              <button
                onClick={() => setScreen('menu')}
                style={{ background: '#24262b', border: '1px solid #3a3d44', color: '#e8e8ea', fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 4, cursor: 'pointer' }}
              >
                MENU
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
