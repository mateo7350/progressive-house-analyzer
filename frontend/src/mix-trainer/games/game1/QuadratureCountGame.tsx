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
import { waveMarker, colors } from '../../../app/theme'
import { Notice } from '../../../app/Notice'
import { Select } from '../../../app/ui/Select'
import { Button } from '../../../app/ui/Button'
import GameFrame, { Choices, Count, Status } from '../../shared/GameFrame'
import Verdict from '../../shared/Verdict'
import { useClock } from '../../shared/frameHooks'

const t = T.mixTrainer.game1QuadratureCountGame
const frame = T.mixTrainer.frame

const DIFFICULTY_LABELS: Record<Difficulty, string> = { easy: T.mixTrainer.game1QuadratureCountGame.facil, medium: T.mixTrainer.game1QuadratureCountGame.media, hard: T.mixTrainer.game1QuadratureCountGame.dificil, extreme: T.mixTrainer.game1QuadratureCountGame.extrema }
const DIFFICULTY_NEEDS_PSSI: Record<Difficulty, boolean> = { easy: true, medium: true, hard: false, extreme: false }

type Screen = 'menu' | 'loading' | 'playing' | 'over'

/** Why the round ended: a wrong number, no time left, or no new question to ask. */
type Ending = 'wrong' | 'timeout' | 'done'

// Chosen to NOT repeat any color already used elsewhere on the CDJ screen
// (deck accents, BPM/MASTER orange, 3-band waveform blue/orange/white):
// cyan for A, a saturated red-orange for B - distinct hues, high mutual
// contrast, and distinct from the waveform's own softer blue/orange.
const MARKER_A_COLOR = waveMarker.pairA
const MARKER_B_COLOR = waveMarker.pairB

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
  const [ending, setEnding] = useState<Ending>('wrong')
  const [praise, setPraise] = useState(false)

  const inputRef = useRef<HTMLInputElement>(null)
  const againRef = useRef<HTMLButtonElement>(null)
  const stateRef = useRef({ question, real, grid, pssi, trackId, difficulty, score })
  stateRef.current = { question, real, grid, pssi, trackId, difficulty, score }

  useEffect(() => {
    setHighScore(getHighScore(difficulty))
  }, [difficulty])

  useClock(screen === 'playing' && active, question, () => {
    setTimeLeft((left) => {
      const next = left - 0.1
      if (next <= 0) {
        endGame('timeout')
        return 0
      }
      return next
    })
  })

  useEffect(() => {
    if (screen === 'playing') inputRef.current?.focus()
    if (screen === 'over') againRef.current?.focus()
  }, [screen, question])

  function endGame(why: Ending, score = stateRef.current.score) {
    const newHigh = reportScore(stateRef.current.difficulty, score)
    setFinalScore(score)
    setHighScore(newHigh)
    setEnding(why)
    setPraise(false)
    setScreen('over')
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
    setPraise(false)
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
        endGame('done', nextScore)
        return
      }
      setPraise(true)
      setQuestion(next)
      setInput('')
      setTimeLeft(TIMER_SECONDS)
    } else {
      endGame('wrong')
    }
  }

  function onInputKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key !== 'Enter') return
    // the same key press must not reach «Otra vez», which takes the focus as soon as the round ends
    e.preventDefault()
    submitAnswer()
  }

  const markers: Marker[] =
    question && real
      ? [
          { timeSeconds: question.a.timeSeconds, label: 'A', sublabel: question.a.label, color: MARKER_A_COLOR },
          { timeSeconds: question.b.timeSeconds, label: 'B', sublabel: question.b.label, color: MARKER_B_COLOR },
        ]
      : []

  const deck = real && realDeck(real, beatTimes, question ? question.a.timeSeconds : 0)

  if (screen === 'menu' || screen === 'loading') {
    return (
      <GameFrame title={t.contarCuadraturas} width={620}>
        <div className="pha-game-card">
          {screen === 'loading' && <div style={{ color: colors.textDim, fontSize: 13 }}>{t.cargandoElTema}</div>}
          {screen === 'menu' && (
            <>
              <div style={{ marginBottom: 20 }}>
                <div className="pha-game-label">{t.track}</div>
                {eligibleTracks === null && <div style={{ fontSize: 12, color: colors.textDim }}>{t.cargandoTemas}</div>}
                {eligibleTracks !== null && eligibleTracks.length === 0 && <div style={{ fontSize: 12.5 }}>{t.noHayTemasQueSirvan}</div>}
                {eligibleTracks !== null && eligibleTracks.length > 0 && (
                  <Select aria-label={t.track} value={trackId} onChange={(e) => setTrackId(e.target.value)} style={{ width: '100%' }}>
                    {eligibleTracks.map((track) => (
                      <option key={track.id} value={track.id}>
                        {track.name} — {artistLabel(track.artist)}
                      </option>
                    ))}
                  </Select>
                )}
              </div>
              <Choices label={t.dificultad} options={DIFFICULTIES} value={difficulty} onChange={setDifficulty} format={(d) => DIFFICULTY_LABELS[d]} />
              {menuError && <Notice kind="error" style={{ fontSize: 12, marginBottom: 12 }}>{menuError}</Notice>}
              <div className="pha-game-start">
                <Button onClick={startGame} disabled={!trackId} kind="primary">{frame.empezar}</Button>
                {highScore > 0 && <span className="pha-game-record">{t.recordEnEstaDificultad(highScore)}</span>}
              </div>
            </>
          )}
        </div>
      </GameFrame>
    )
  }

  return (
    <GameFrame title={t.contarCuadraturas} width={900}>
      {question && deck && (
        <>
          <Status time={timeLeft} total={TIMER_SECONDS} low={3}>
            <Count label={frame.puntos} value={screen === 'over' ? finalScore : score} data-points />
            {praise && screen === 'playing' && <span key={score} className="pha-game-count"><Verdict ok>{frame.bien}</Verdict></span>}
          </Status>

          <div style={{ marginBottom: 20 }}>
            <CDJScreen deck={deck} mode="threeBand" isMaster markers={markers} minimal />
          </div>

          {screen === 'playing' && (
            <div className="pha-game-result">
              <label htmlFor="pha-count">{t.cuantasCuadraturasHayEntreA}</label>
              <input
                id="pha-count"
                ref={inputRef}
                type="text"
                inputMode="numeric"
                pattern="[0-9]*"
                autoComplete="off"
                value={input}
                onChange={(e) => { setInput(e.target.value.replace(/[^0-9]/g, '')); setPraise(false) }}
                onKeyDown={onInputKeyDown}
                style={{ width: 72, fontSize: 18, textAlign: 'center' }}
              />
              <Button onClick={submitAnswer} kind="primary">{frame.contestar}</Button>
            </div>
          )}

          {screen === 'over' && (
            <div data-gameover>
              <div className="pha-game-result">
                <span role="status">
                  <Verdict ok={ending === 'done'}>
                    {ending === 'wrong' ? t.eranPusiste(question.correctAnswer, input) : ending === 'timeout' ? t.seAcaboElTiempoEran(question.correctAnswer) : t.noQuedanPreguntas} {frame.terminasteCon(finalScore)}
                  </Verdict>
                </span>
                <Button ref={againRef} onClick={startGame} onKeyDown={(e) => { if (e.repeat) e.preventDefault() }} kind="primary">{frame.otraVez}</Button>
                <Button onClick={() => setScreen('menu')}>{frame.cambiarOpciones}</Button>
              </div>
              {highScore > 0 && <div className="pha-game-record" style={{ textAlign: 'center', marginTop: 10 }}>{t.recordEnEstaDificultad(highScore)}</div>}
            </div>
          )}
        </>
      )}
    </GameFrame>
  )
}
