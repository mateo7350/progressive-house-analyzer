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
import { colors } from '../../../app/theme'
import Verdict from '../../shared/Verdict'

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
      <div style={{ minHeight: '100vh', background: colors.bg, fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: colors.text, padding: '28px 24px 40px', boxSizing: 'border-box' }}>
        <div style={{ maxWidth: 640, margin: '0 auto' }}>
          <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>{T.mixTrainer.game6ColorCompatibilityGame.coloresCompatibles}</div>
          <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 20 }}>
            {T.mixTrainer.game6ColorCompatibilityGame.marcaLosColoresCompatiblesCon}
          </div>

          <div style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 24 }}>
            <div style={{ fontSize: 11, color: colors.textDim, letterSpacing: 1, marginBottom: 10 }}>{T.mixTrainer.game6ColorCompatibilityGame.tiempoPorPregunta}</div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 20 }}>
              {TIMER_OPTIONS.map((opt) => (
                <button
                  key={String(opt)}
                  onClick={() => setTimerSeconds(opt)}
                  style={{
                    flex: '1 1 100px',
                    padding: '10px 8px',
                    borderRadius: 4,
                    border: '1px solid ' + (timerSeconds === opt ? colors.limeEdge : colors.buttonBorder),
                    background: timerSeconds === opt ? colors.lime : colors.raised,
                    color: timerSeconds === opt ? colors.onLime : colors.textDim,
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

            <div style={{ fontSize: 11, color: colors.textDim, letterSpacing: 1, marginBottom: 10 }}>{T.mixTrainer.game6ColorCompatibilityGame.cantidadDeVidas}</div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 20 }}>
              {LIVES_OPTIONS.map((opt) => (
                <button
                  key={String(opt)}
                  onClick={() => setLives(opt)}
                  style={{
                    flex: '1 1 100px',
                    padding: '10px 8px',
                    borderRadius: 4,
                    border: '1px solid ' + (lives === opt ? colors.limeEdge : colors.buttonBorder),
                    background: lives === opt ? colors.lime : colors.raised,
                    color: lives === opt ? colors.onLime : colors.textDim,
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

            <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 20 }}>
              {T.mixTrainer.game6ColorCompatibilityGame.mejorRacha}<strong style={{ color: colors.text }}>{highScore}</strong>
            </div>

            <button
              onClick={startGame}
              style={{ background: colors.lime, border: 'none', color: colors.onLime, fontWeight: 700, fontSize: 13, padding: '12px 24px', borderRadius: 6, cursor: 'pointer', letterSpacing: 0.5 }}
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
      <div style={{ minHeight: '100vh', background: colors.bg, fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: colors.text, padding: '28px 24px 40px', boxSizing: 'border-box' }}>
        <div style={{ maxWidth: 640, margin: '0 auto' }}>
          <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 20 }}>{T.mixTrainer.game6ColorCompatibilityGame.coloresCompatibles}</div>
          <div style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 24, textAlign: 'center' }}>
            <div style={{ fontSize: 18, fontWeight: 700, color: colors.text, marginBottom: 16 }}>{T.mixTrainer.game6ColorCompatibilityGame.finDelJuego}</div>
            <div style={{ fontSize: 13, color: colors.textDim }}>{T.mixTrainer.game6ColorCompatibilityGame.racha2}</div>
            <div style={{ fontSize: 36, fontWeight: 700, marginBottom: 12 }}>{finalStreak}</div>
            <div style={{ fontSize: 12, color: colors.textDim }}>
              {T.mixTrainer.game6ColorCompatibilityGame.mejorRacha}<strong style={{ color: colors.text }}>{highScore}</strong>
            </div>
            <div style={{ marginTop: 20, display: 'flex', gap: 10, justifyContent: 'center' }}>
              <button
                onClick={startGame}
                style={{ background: colors.lime, border: 'none', color: colors.onLime, fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game6ColorCompatibilityGame.jugarDeNuevo}
              </button>
              <button
                onClick={() => setScreen('setup')}
                style={{ background: colors.raised, border: `1px solid ${colors.buttonBorder}`, color: colors.text, fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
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
    <div style={{ minHeight: '100vh', background: colors.bg, fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: colors.text, padding: '28px 24px 40px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 640, margin: '0 auto' }}>
        <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>{T.mixTrainer.game6ColorCompatibilityGame.coloresCompatibles}</div>
        <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 20 }}>
          {T.mixTrainer.game6ColorCompatibilityGame.marcaLosColoresCompatiblesCon}
        </div>

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <div style={{ fontSize: 12, color: colors.textDim }}>
            {T.mixTrainer.game6ColorCompatibilityGame.racha}<strong data-streak style={{ color: colors.text, fontSize: 16 }}>{streak}</strong>
          </div>
          {timerSeconds !== null && (
            <div style={{ fontFamily: '"JetBrains Mono",ui-monospace,Consolas,monospace', fontSize: 18, fontWeight: 700, color: colors.text }}>
              {T.mixTrainer.game6ColorCompatibilityGame.s(timeLeft.toFixed(1))}
            </div>
          )}
          <div style={{ fontSize: 12, color: colors.textDim }}>
            {T.mixTrainer.game6ColorCompatibilityGame.mejor}<strong style={{ color: colors.text, fontSize: 16 }}>{highScore}</strong>
          </div>
        </div>
        {lives !== null && (
          <div data-lives={livesLeft} style={{ textAlign: 'center', fontSize: 14, letterSpacing: 2, marginBottom: 8, color: colors.text }}>
            {'♥'.repeat(livesLeft)}
            <span style={{ color: colors.textFaint }}>{'♥'.repeat(Math.max(0, lives - livesLeft))}</span>
          </div>
        )}
        {timerSeconds !== null && (
          <div style={{ height: 4, background: colors.raised, borderRadius: 2, marginBottom: 16, overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${Math.max(0, (timeLeft / timerSeconds) * 100)}%`, background: timeLeft <= timerSeconds * 0.3 ? colors.text : colors.lime, transition: 'width 0.1s linear' }} />
          </div>
        )}

        <div style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 24 }}>
          <div style={{ textAlign: 'center', marginBottom: 20 }}>
            <div style={{ fontSize: 11, color: colors.textDim, letterSpacing: 1, marginBottom: 8 }}>{T.mixTrainer.game6ColorCompatibilityGame.colorBase}</div>
            <div data-swatch={question.base.name} style={{ width: 56, height: 56, borderRadius: '50%', background: question.base.hex, margin: '0 auto', border: `3px solid ${colors.dotEdge}`, boxShadow: `0 0 0 1px ${colors.dotEdge}` }} />
            {feedback?.timedOut && <div style={{ fontSize: 12, color: colors.text, marginTop: 8 }}>{T.mixTrainer.game6ColorCompatibilityGame.seAcaboElTiempo}</div>}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 10, marginBottom: 18 }}>
            {question.candidates.map((c) => {
              const isMarked = marked.has(c.color.name)
              let border = isMarked ? colors.limeEdge : colors.buttonBorder
              let bg = isMarked ? colors.selected : colors.raised
              const verdict = feedback ? isMarked === c.compatible : null
              if (verdict !== null) border = bg = colors.selected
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
                    color: colors.text,
                    cursor: feedback ? 'default' : 'pointer',
                    opacity: 1, // the answer is what the game teaches: never dimmed like a disabled control
                    outline: verdict === null ? 'none' : `2px ${verdict ? 'solid' : 'dashed'} ${colors.text}`,
                  }}
                >
                  <div style={{ width: 30, height: 30, borderRadius: '50%', background: c.color.hex, border: `2px solid ${colors.dotEdge}`, boxShadow: `0 0 0 1px ${colors.dotEdge}` }} />
                  {verdict !== null && <div style={{ fontSize: 11, fontWeight: 700 }}><Verdict ok={verdict}>{verdict ? T.mixTrainer.game6ColorCompatibilityGame.bien : T.mixTrainer.game6ColorCompatibilityGame.mal}</Verdict></div>}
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
                background: feedback ? colors.off : colors.lime,
                border: 'none',
                color: feedback ? colors.textFaint : colors.onLime,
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
