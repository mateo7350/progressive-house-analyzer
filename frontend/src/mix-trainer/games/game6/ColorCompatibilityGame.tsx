// GAME 6: which colours mix - main UI. Shows a base arc plus the six arcs
// (the base included, no keys visible on either); the player taps to mark
// which ones are compatible, then confirms. A setup
// screen picks the per-question timer and the lives for this round (both
// persisted per-game in localStorage). With limited lives, each wrong/
// timed-out answer costs one life; hitting 0 ends the round with a
// game-over screen. "Ilimitado" never ends the round - a wrong answer only
// resets the streak, as before.
import { useEffect, useRef, useState } from 'react'
import { generateQuestion, resolveOutcome, stepsLabel, type CompatibilityQuestion } from './colorCompatibilityEngine'
import { getHighScore, reportScore } from './highScoreStorage'
import { WheelGlossary } from './WheelGlossary'
import { TIMER_OPTIONS, getTimerPreference, setTimerPreference, timerLabel } from '../../shared/timerPreference'
import { LIVES_OPTIONS, getLivesPreference, livesLabel, setLivesPreference } from '../../shared/livesPreference'
import { T } from '../../../texts'

const TIMER_STORAGE_KEY = 'mixtrainer.colorCompatibility.timerSeconds'
const LIVES_STORAGE_KEY = 'mixtrainer.colorCompatibility.lives'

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

  useEffect(() => {
    if (screen !== 'playing' || timerSeconds === null || !active) return
    if (stateRef.current.feedback) return
    const interval = setInterval(() => {
      setTimeLeft((t) => {
        const next = t - 0.1
        if (next <= 0) {
          if (!stateRef.current.feedback) resolveAnswer(true)
          return 0
        }
        return next
      })
    }, 100)
    return () => clearInterval(interval)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [screen, question, timerSeconds, active])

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
      <div style={{ minHeight: '100vh', background: 'oklch(0.16 0.012 250)', fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: 'oklch(0.95 0.006 60)', padding: '28px 24px 40px', boxSizing: 'border-box' }}>
        <div style={{ maxWidth: 640, margin: '0 auto' }}>
          <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>{T.mixTrainer.game6ColorCompatibilityGame.coloresCompatibles}</div>
          <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 20 }}>
            {T.mixTrainer.game6ColorCompatibilityGame.marcaLosColoresCompatiblesCon}
          </div>

          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 24 }}>
            <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 10 }}>{T.mixTrainer.game6ColorCompatibilityGame.tiempoPorPregunta}</div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 20 }}>
              {TIMER_OPTIONS.map((opt) => (
                <button
                  key={String(opt)}
                  onClick={() => setTimerSeconds(opt)}
                  style={{
                    flex: '1 1 100px',
                    padding: '10px 8px',
                    borderRadius: 4,
                    border: '1px solid ' + (timerSeconds === opt ? 'oklch(0.60 0.135 280)' : 'oklch(0.36 0.016 250)'),
                    background: timerSeconds === opt ? 'oklch(0.60 0.135 280)' : 'oklch(0.23 0.014 250)',
                    color: timerSeconds === opt ? '#fff' : 'oklch(0.68 0.01 250)',
                    fontWeight: 700,
                    fontSize: 12,
                    letterSpacing: 0.5,
                    cursor: 'pointer',
                  }}
                >
                  {timerLabel(opt)}
                </button>
              ))}
            </div>

            <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 10 }}>{T.mixTrainer.game6ColorCompatibilityGame.cantidadDeVidas}</div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 20 }}>
              {LIVES_OPTIONS.map((opt) => (
                <button
                  key={String(opt)}
                  onClick={() => setLives(opt)}
                  style={{
                    flex: '1 1 100px',
                    padding: '10px 8px',
                    borderRadius: 4,
                    border: '1px solid ' + (lives === opt ? 'oklch(0.60 0.135 280)' : 'oklch(0.36 0.016 250)'),
                    background: lives === opt ? 'oklch(0.60 0.135 280)' : 'oklch(0.23 0.014 250)',
                    color: lives === opt ? '#fff' : 'oklch(0.68 0.01 250)',
                    fontWeight: 700,
                    fontSize: 12,
                    letterSpacing: 0.5,
                    cursor: 'pointer',
                  }}
                >
                  {livesLabel(opt)}
                </button>
              ))}
            </div>

            <WheelGlossary />

            <div style={{ fontSize: 11, color: 'oklch(0.52 0.012 250)', marginBottom: 20 }}>
              {T.mixTrainer.game6ColorCompatibilityGame.mejorRacha}<strong style={{ color: 'oklch(0.60 0.135 280)' }}>{highScore}</strong>
            </div>

            <button
              onClick={startGame}
              style={{ background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '12px 24px', borderRadius: 6, cursor: 'pointer', letterSpacing: 0.5 }}
            >
              {T.mixTrainer.game6ColorCompatibilityGame.empezar}
            </button>
          </div>
        </div>
      </div>
    )
  }

  if (screen === 'gameover') {
    return (
      <div style={{ minHeight: '100vh', background: 'oklch(0.16 0.012 250)', fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: 'oklch(0.95 0.006 60)', padding: '28px 24px 40px', boxSizing: 'border-box' }}>
        <div style={{ maxWidth: 640, margin: '0 auto' }}>
          <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 20 }}>{T.mixTrainer.game6ColorCompatibilityGame.coloresCompatibles}</div>
          <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 24, textAlign: 'center' }}>
            <div style={{ fontSize: 18, fontWeight: 700, color: 'oklch(0.72 0.12 25)', marginBottom: 16 }}>{T.mixTrainer.game6ColorCompatibilityGame.finDelJuego}</div>
            <div style={{ fontSize: 13, color: 'oklch(0.68 0.01 250)' }}>{T.mixTrainer.game6ColorCompatibilityGame.racha2}</div>
            <div style={{ fontSize: 36, fontWeight: 700, marginBottom: 12 }}>{finalStreak}</div>
            <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
              {T.mixTrainer.game6ColorCompatibilityGame.mejorRacha}<strong style={{ color: 'oklch(0.60 0.135 280)' }}>{highScore}</strong>
            </div>
            <div style={{ marginTop: 20, display: 'flex', gap: 10, justifyContent: 'center' }}>
              <button
                onClick={startGame}
                style={{ background: 'oklch(0.60 0.135 280)', border: 'none', color: '#fff', fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game6ColorCompatibilityGame.jugarDeNuevo}
              </button>
              <button
                onClick={() => setScreen('setup')}
                style={{ background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.36 0.016 250)', color: 'oklch(0.95 0.006 60)', fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game6ColorCompatibilityGame.configuracion}
              </button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div style={{ minHeight: '100vh', background: 'oklch(0.16 0.012 250)', fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: 'oklch(0.95 0.006 60)', padding: '28px 24px 40px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 640, margin: '0 auto' }}>
        <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>{T.mixTrainer.game6ColorCompatibilityGame.coloresCompatibles}</div>
        <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)', marginBottom: 20 }}>
          {T.mixTrainer.game6ColorCompatibilityGame.marcaLosColoresCompatiblesCon}
        </div>

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
            {T.mixTrainer.game6ColorCompatibilityGame.racha}<strong data-streak style={{ color: 'oklch(0.95 0.006 60)', fontSize: 16 }}>{streak}</strong>
          </div>
          {timerSeconds !== null && (
            <div style={{ fontFamily: '"JetBrains Mono",ui-monospace,Consolas,monospace', fontSize: 18, fontWeight: 700, color: timeLeft <= timerSeconds * 0.3 ? 'oklch(0.72 0.12 25)' : 'oklch(0.60 0.135 280)' }}>
              {T.mixTrainer.game6ColorCompatibilityGame.s(timeLeft.toFixed(1))}
            </div>
          )}
          <div style={{ fontSize: 12, color: 'oklch(0.68 0.01 250)' }}>
            {T.mixTrainer.game6ColorCompatibilityGame.mejor}<strong style={{ color: 'oklch(0.60 0.135 280)', fontSize: 16 }}>{highScore}</strong>
          </div>
        </div>
        {lives !== null && (
          <div data-lives={livesLeft} style={{ textAlign: 'center', fontSize: 14, letterSpacing: 2, marginBottom: 8, color: 'oklch(0.72 0.12 25)' }}>
            {'♥'.repeat(livesLeft)}
            <span style={{ color: 'oklch(0.36 0.016 250)' }}>{'♥'.repeat(Math.max(0, lives - livesLeft))}</span>
          </div>
        )}
        {timerSeconds !== null && (
          <div style={{ height: 4, background: 'oklch(0.23 0.014 250)', borderRadius: 2, marginBottom: 16, overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${Math.max(0, (timeLeft / timerSeconds) * 100)}%`, background: timeLeft <= timerSeconds * 0.3 ? 'oklch(0.72 0.12 25)' : 'oklch(0.60 0.135 280)', transition: 'width 0.1s linear' }} />
          </div>
        )}

        <div style={{ background: 'oklch(0.19 0.013 250)', border: '1px solid oklch(0.30 0.014 250)', borderRadius: 10, padding: 24 }}>
          <div style={{ textAlign: 'center', marginBottom: 20 }}>
            <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 8 }}>{T.mixTrainer.game6ColorCompatibilityGame.colorBase}</div>
            <div data-swatch={question.base.name} style={{ width: 56, height: 56, borderRadius: '50%', background: question.base.hex, margin: '0 auto', border: '3px solid rgba(255,255,255,0.35)', boxShadow: '0 0 0 1px rgba(0,0,0,0.4)' }} />
            {feedback?.timedOut && <div style={{ fontSize: 12, color: 'oklch(0.72 0.12 25)', marginTop: 8 }}>{T.mixTrainer.game6ColorCompatibilityGame.seAcaboElTiempo}</div>}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 10, marginBottom: 18 }}>
            {question.candidates.map((c) => {
              const isMarked = marked.has(c.color.name)
              let border = isMarked ? 'oklch(0.60 0.135 280)' : 'oklch(0.36 0.016 250)'
              let bg = isMarked ? 'oklch(0.28 0.05 280)' : 'oklch(0.23 0.014 250)'
              if (feedback) {
                const correct = isMarked === c.compatible
                border = bg = correct ? 'oklch(0.60 0.16 145)' : 'oklch(0.55 0.18 25)'
              }
              return (
                <button
                  key={c.color.name}
                  data-option={c.color.name}
                  aria-pressed={isMarked}
                  onClick={() => toggleCandidate(c.color.name)}
                  disabled={!!feedback}
                  style={{
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    gap: 6,
                    padding: '12px 6px',
                    borderRadius: 8,
                    border: `1px solid ${border}`,
                    background: bg,
                    color: '#fff',
                    cursor: feedback ? 'default' : 'pointer',
                    opacity: 1, // the answer is what the game teaches: never dimmed like a disabled control
                  }}
                >
                  <div style={{ width: 30, height: 30, borderRadius: '50%', background: c.color.hex, border: '2px solid rgba(255,255,255,0.25)', boxShadow: '0 0 0 1px rgba(0,0,0,0.4)' }} />
                  {feedback && (
                    <div style={{ fontSize: 10, fontWeight: 700, textAlign: 'center' }}>{c.compatible ? T.mixTrainer.game6ColorCompatibilityGame.compatible : T.mixTrainer.game6ColorCompatibilityGame.noCompatible} · {stepsLabel(c.steps)}</div>
                  )}
                </button>
              )
            })}
          </div>

          <div style={{ textAlign: 'center' }}>
            <button
              onClick={confirm}
              disabled={!!feedback}
              style={{
                background: feedback ? 'oklch(0.30 0.02 250)' : 'oklch(0.60 0.135 280)',
                border: 'none',
                color: '#fff',
                fontWeight: 700,
                fontSize: 13,
                padding: '12px 28px',
                borderRadius: 6,
                cursor: feedback ? 'default' : 'pointer',
                letterSpacing: 0.5,
              }}
            >
              {T.mixTrainer.game6ColorCompatibilityGame.confirmar}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
