// GAME 5: what a colour means - main UI. Shows a colour swatch; the player
// picks its meaning (Neutro, Voz or the keys of its arc). A setup screen
// picks the per-question timer and the lives for this round (both persisted
// per-game in localStorage), and shows what each colour means (never during
// play - that would turn the glossary into a cheat sheet). With limited lives, each
// wrong/timed-out answer costs one life; hitting 0 ends the round with a
// game-over screen. With no limit of lives the round never ends - a wrong answer only
// resets the streak, as before.
import { useRef, useState } from 'react'
import { generateQuestion, resolveOutcome, type ColorMeaningQuestion } from './colorMeaningEngine'
import { getHighScore, reportScore } from './highScoreStorage'
import { COLORS, meaningLabel, shuffled, type MixColor } from '../../shared/colorSystem'
import { MeaningGlossary } from './MeaningGlossary'
import { TIMER_OPTIONS, getTimerPreference, setTimerPreference, timerLabel } from '../../shared/timerPreference'
import { LIVES_OPTIONS, getLivesPreference, livesLabel, setLivesPreference } from '../../shared/livesPreference'
import { T } from '../../../texts'
import { colors } from '../../../app/theme'
import Verdict from '../../shared/Verdict'
import ColorGameOver from '../../shared/ColorGameOver'
import GameFrame, { Choices, Count, Lives, Status } from '../../shared/GameFrame'
import { useClock } from '../../shared/frameHooks'
import { Button } from '../../../app/ui/Button'

const TIMER_STORAGE_KEY = 'mixtrainer.colorMeaning.timerSeconds'
const LIVES_STORAGE_KEY = 'mixtrainer.colorMeaning.lives'

const t = T.mixTrainer.game5ColorMeaningGame
const frame = T.mixTrainer.frame

interface ColorMeaningGameProps {
  active?: boolean
}

type Screen = 'setup' | 'playing' | 'gameover'

export default function ColorMeaningGame({ active = true }: ColorMeaningGameProps) {
  const [screen, setScreen] = useState<Screen>('setup')
  const [timerSeconds, setTimerSeconds] = useState<number | null>(() => getTimerPreference(TIMER_STORAGE_KEY))
  const [lives, setLives] = useState<number | null>(() => getLivesPreference(LIVES_STORAGE_KEY))
  const [livesLeft, setLivesLeft] = useState(lives ?? 0)
  const [question, setQuestion] = useState<ColorMeaningQuestion>(() => generateQuestion())
  // Reshuffled on every question so the eight options' screen positions
  // never stay fixed - answering shouldn't be learnable as muscle memory.
  const [order, setOrder] = useState<MixColor[]>(() => shuffled(COLORS))
  const [marked, setMarked] = useState<string | null>(null)
  const [streak, setStreak] = useState(0)
  const [finalStreak, setFinalStreak] = useState(0)
  const [highScore, setHighScore] = useState(() => getHighScore())
  const [feedback, setFeedback] = useState<{ correct: boolean; timedOut: boolean } | null>(null)
  const [timeLeft, setTimeLeft] = useState(timerSeconds ?? 0)

  const stateRef = useRef({ question, marked, feedback, streak, lives, livesLeft })
  stateRef.current = { question, marked, feedback, streak, lives, livesLeft }

  // the clock stops once the question is answered
  useClock(screen === 'playing' && timerSeconds !== null && active && !feedback, question, () => {
    setTimeLeft((left) => {
      const next = left - 0.1
      if (next <= 0) {
        if (!stateRef.current.feedback) resolveAnswer(true)
        return 0
      }
      return next
    })
  })

  function choose(name: string) {
    if (feedback) return
    setMarked(name)
  }

  function resolveAnswer(timedOut: boolean) {
    const s = stateRef.current
    const correct = resolveOutcome(s.question, s.marked, timedOut)
    const nextStreak = correct ? s.streak + 1 : 0
    setStreak(nextStreak)
    setHighScore(reportScore(nextStreak))
    setFeedback({ correct, timedOut })

    let nextLivesLeft = s.livesLeft
    if (!correct && s.lives !== null) {
      nextLivesLeft = Math.max(0, s.livesLeft - 1)
      setLivesLeft(nextLivesLeft)
    }
    const gameOver = !correct && s.lives !== null && nextLivesLeft <= 0

    setTimeout(() => {
      if (gameOver) {
        setFinalStreak(s.streak)
        setScreen('gameover')
        return
      }
      setQuestion(generateQuestion(s.question))
      setOrder(shuffled(COLORS))
      setMarked(null)
      setFeedback(null)
      setTimeLeft(timerSeconds ?? 0)
    }, correct ? 550 : 1400)
  }

  function confirm() {
    if (feedback) return
    resolveAnswer(false)
  }

  function startGame() {
    setTimerPreference(TIMER_STORAGE_KEY, timerSeconds)
    setLivesPreference(LIVES_STORAGE_KEY, lives)
    setQuestion(generateQuestion())
    setOrder(shuffled(COLORS))
    setMarked(null)
    setFeedback(null)
    setStreak(0)
    setLivesLeft(lives ?? 0)
    setTimeLeft(timerSeconds ?? 0)
    setScreen('playing')
  }

  if (screen === 'setup') {
    return (
      <GameFrame title={t.queSignificaElColor} width={620}>
        <div className="pha-game-card">
          <Choices label={frame.tiempoPorPregunta} options={TIMER_OPTIONS} value={timerSeconds} onChange={setTimerSeconds} format={timerLabel} />
          <Choices label={frame.vidas} options={LIVES_OPTIONS} value={lives} onChange={setLives} format={livesLabel} />
          <MeaningGlossary />
          <div className="pha-game-start">
            <Button onClick={startGame} kind="primary">{frame.empezar}</Button>
            {highScore > 0 && <span className="pha-game-record">{frame.tuRecord(highScore)}</span>}
          </div>
        </div>
      </GameFrame>
    )
  }

  if (screen === 'gameover') {
    return (
      <GameFrame title={t.queSignificaElColor} width={560}>
        <ColorGameOver streak={finalStreak} record={highScore} onAgain={startGame} onOptions={() => setScreen('setup')} />
      </GameFrame>
    )
  }

  return (
    <GameFrame title={t.queSignificaElColor} width={620}>
      <Status time={timerSeconds === null ? null : timeLeft} total={timerSeconds}>
        {lives !== null && <Lives left={livesLeft} total={lives} />}
        <Count label={frame.racha} value={streak} data-streak />
      </Status>

      <div className="pha-game-card">
        <div style={{ textAlign: 'center', marginBottom: 20 }}>
          <div data-swatch={question.color.name} style={{ width: 72, height: 72, borderRadius: '50%', background: question.color.hex, margin: '0 auto', border: `2px solid ${colors.dotEdge}` }} />
          <div style={{ fontSize: 12, color: colors.textDim, marginTop: 10 }}>{t.queSignificaEsteColorEn}</div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 10, marginBottom: 16 }}>
          {order.map((option) => {
            const isMarked = marked === option.name
            const isRight = option.name === question.color.name
            const verdict = feedback && (isRight || isMarked) ? isRight : null
            return (
              <button
                type="button"
                key={option.name}
                className="pha-game-option"
                data-option={option.name}
                aria-pressed={isMarked}
                data-truth={feedback ? (isRight ? 'yes' : isMarked ? 'no' : 'dim') : undefined}
                data-mine={feedback && isMarked && !isRight ? 'wrong' : undefined}
                onClick={() => choose(option.name)}
                disabled={!!feedback}
              >
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
                  {meaningLabel(option)}
                  {option.camelot && <span style={{ fontSize: 11, fontWeight: 600, color: colors.textFaint }}>{option.camelot}</span>}
                  {verdict !== null && (
                    <span className={isMarked ? undefined : 'pha-game-reveal'}><Verdict ok={verdict}><span className="pha-sr-only">{verdict ? t.correcta : t.incorrecta}</span></Verdict></span>
                  )}
                </span>
              </button>
            )
          })}
        </div>

        <div className="pha-game-said">
          {!feedback && <Button onClick={confirm} kind="primary">{frame.contestar}</Button>}
          <span role="status">{feedback && <Verdict ok={feedback.correct}>{feedback.timedOut ? frame.seAcaboElTiempo : feedback.correct ? frame.bien : t.malEraLaMarcada}</Verdict>}</span>
        </div>
      </div>
    </GameFrame>
  )
}
