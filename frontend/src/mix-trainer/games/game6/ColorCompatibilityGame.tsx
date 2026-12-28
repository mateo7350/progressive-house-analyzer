// GAME 6: which colours mix - main UI. Shows a base arc plus the six arcs
// (the base included, no keys visible on either); the player taps to mark
// which ones are compatible, then confirms. A setup
// screen picks the per-question timer and the lives for this round (both
// persisted per-game in localStorage). With limited lives, each wrong/
// timed-out answer costs one life; hitting 0 ends the round with a
// game-over screen. With no limit of lives the round never ends - a wrong answer only
// resets the streak, as before.
import { useRef, useState } from 'react'
import { generateQuestion, resolveOutcome, stepsLabel, type CompatibilityQuestion } from './colorCompatibilityEngine'
import { getHighScore, reportScore } from './highScoreStorage'
import { WheelGlossary } from './WheelGlossary'
import { TIMER_OPTIONS, getTimerPreference, setTimerPreference, timerLabel } from '../../shared/timerPreference'
import { LIVES_OPTIONS, getLivesPreference, livesLabel, setLivesPreference } from '../../shared/livesPreference'
import { T } from '../../../texts'
import { colors } from '../../../app/theme'
import Verdict from '../../shared/Verdict'
import ColorGameOver from '../../shared/ColorGameOver'
import GameFrame, { Choices, Count, Lives, Status } from '../../shared/GameFrame'
import { useClock } from '../../shared/frameHooks'
import { Button } from '../../../app/ui/Button'

const TIMER_STORAGE_KEY = 'mixtrainer.colorCompatibility.timerSeconds'
const LIVES_STORAGE_KEY = 'mixtrainer.colorCompatibility.lives'

const t = T.mixTrainer.game6ColorCompatibilityGame
const frame = T.mixTrainer.frame

interface ColorCompatibilityGameProps {
  active?: boolean
}

type Screen = 'setup' | 'playing' | 'gameover'

export default function ColorCompatibilityGame({ active = true }: ColorCompatibilityGameProps) {
  const [screen, setScreen] = useState<Screen>('setup')
  const [timerSeconds, setTimerSeconds] = useState<number | null>(() => getTimerPreference(TIMER_STORAGE_KEY))
  const [lives, setLives] = useState<number | null>(() => getLivesPreference(LIVES_STORAGE_KEY))
  const [livesLeft, setLivesLeft] = useState(lives ?? 0)
  const [question, setQuestion] = useState<CompatibilityQuestion>(() => generateQuestion())
  const [marked, setMarked] = useState<Set<string>>(new Set())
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

  function toggleCandidate(name: string) {
    if (feedback) return
    setMarked((prev) => {
      const next = new Set(prev)
      if (next.has(name)) next.delete(name)
      else next.add(name)
      return next
    })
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
      setMarked(new Set())
      setFeedback(null)
      setTimeLeft(timerSeconds ?? 0)
    }, correct ? 700 : 1700)
  }

  function confirm() {
    if (feedback) return
    resolveAnswer(false)
  }

  function startGame() {
    setTimerPreference(TIMER_STORAGE_KEY, timerSeconds)
    setLivesPreference(LIVES_STORAGE_KEY, lives)
    setQuestion(generateQuestion())
    setMarked(new Set())
    setFeedback(null)
    setStreak(0)
    setLivesLeft(lives ?? 0)
    setTimeLeft(timerSeconds ?? 0)
    setScreen('playing')
  }

  if (screen === 'setup') {
    return (
      <GameFrame title={t.coloresCompatibles} width={620}>
        <div className="pha-game-card">
          <Choices label={frame.tiempoPorPregunta} options={TIMER_OPTIONS} value={timerSeconds} onChange={setTimerSeconds} format={timerLabel} />
          <Choices label={frame.vidas} options={LIVES_OPTIONS} value={lives} onChange={setLives} format={livesLabel} />
          <WheelGlossary />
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
      <GameFrame title={t.coloresCompatibles} width={560}>
        <ColorGameOver streak={finalStreak} record={highScore} onAgain={startGame} onOptions={() => setScreen('setup')} />
      </GameFrame>
    )
  }

  return (
    <GameFrame title={t.coloresCompatibles} width={620}>
      <Status time={timerSeconds === null ? null : timeLeft} total={timerSeconds}>
        {lives !== null && <Lives left={livesLeft} total={lives} />}
        <Count label={frame.racha} value={streak} data-streak />
      </Status>

      <div className="pha-game-card">
        <div style={{ textAlign: 'center', marginBottom: 20 }}>
          <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 10 }}>{t.marcaTodosLosQueVanCon}</div>
          <div data-swatch={question.base.name} style={{ width: 72, height: 72, borderRadius: '50%', background: question.base.hex, margin: '0 auto', border: `2px solid ${colors.dotEdge}` }} />
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 10, marginBottom: 16 }}>
          {question.candidates.map((c) => {
            const isMarked = marked.has(c.color.name)
            const right = isMarked === c.compatible
            return (
              <button
                type="button"
                key={c.color.name}
                className="pha-game-option"
                data-option={c.color.name}
                aria-pressed={isMarked}
                data-truth={feedback ? (c.compatible ? 'yes' : 'no') : undefined}
                data-mine={feedback && !right ? 'wrong' : undefined}
                onClick={() => toggleCandidate(c.color.name)}
                disabled={!!feedback}
                style={{ minHeight: 80 }}
              >
                <span aria-hidden style={{ width: 28, height: 28, borderRadius: '50%', background: c.color.hex, border: `2px solid ${colors.dotEdge}` }} />
                <span className="pha-sr-only">{c.color.title}</span>
                {feedback && (
                  <span className="pha-game-reveal" style={{ fontSize: 11.5 }}>
                    <Verdict ok={right}>{c.compatible ? t.va(stepsLabel(c.steps)) : t.noVa(stepsLabel(c.steps))}</Verdict>
                  </span>
                )}
              </button>
            )
          })}
        </div>

        <div className="pha-game-said">
          {!feedback && <Button onClick={confirm} kind="primary">{frame.contestar}</Button>}
          <span role="status">{feedback && <Verdict ok={feedback.correct}>{feedback.timedOut ? frame.seAcaboElTiempo : feedback.correct ? frame.bien : t.malMiraLosQueFallaste}</Verdict>}</span>
        </div>
      </div>
    </GameFrame>
  )
}
