// GAME 5: what a colour means - main UI. Shows a colour swatch; the player
// picks its meaning (Neutro, Voz or the keys of its arc). A setup screen
// picks the per-question timer and the lives for this round (both persisted
// per-game in localStorage), and shows what each colour means (never during
// play - that would turn the glossary into a cheat sheet). With limited lives, each
// wrong/timed-out answer costs one life; hitting 0 ends the round with a
// game-over screen. "Ilimitado" never ends the round - a wrong answer only
// resets the streak, as before.
import { useEffect, useRef, useState } from 'react'
import { generateQuestion, resolveOutcome, type ColorMeaningQuestion } from './colorMeaningEngine'
import { getHighScore, reportScore } from './highScoreStorage'
import { COLORS, meaningLabel, shuffled, type MixColor } from '../../shared/colorSystem'
import { MeaningGlossary } from './MeaningGlossary'
import { TIMER_OPTIONS, getTimerPreference, setTimerPreference, timerLabel } from '../../shared/timerPreference'
import { LIVES_OPTIONS, getLivesPreference, livesLabel, setLivesPreference } from '../../shared/livesPreference'
import { T } from '../../../texts'
import { colors } from '../../../app/theme'
import Verdict from '../../shared/Verdict'

const TIMER_STORAGE_KEY = 'mixtrainer.colorMeaning.timerSeconds'
const LIVES_STORAGE_KEY = 'mixtrainer.colorMeaning.lives'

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
      <div style={{ minHeight: '100vh', background: colors.bg, fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: colors.text, padding: '28px 24px 40px', boxSizing: 'border-box' }}>
        <div style={{ maxWidth: 560, margin: '0 auto' }}>
          <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>{T.mixTrainer.game5ColorMeaningGame.queSignificaElColor}</div>
          <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 20 }}>
            {T.mixTrainer.game5ColorMeaningGame.queSignificaEsteColorEn}
          </div>

          <div style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 24 }}>
            <div style={{ fontSize: 11, color: colors.textDim, letterSpacing: 1, marginBottom: 10 }}>{T.mixTrainer.game5ColorMeaningGame.tiempoPorPregunta}</div>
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

            <div style={{ fontSize: 11, color: colors.textDim, letterSpacing: 1, marginBottom: 10 }}>{T.mixTrainer.game5ColorMeaningGame.cantidadDeVidas}</div>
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

            <MeaningGlossary />

            <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 20 }}>
              {T.mixTrainer.game5ColorMeaningGame.mejorRacha}<strong style={{ color: colors.text }}>{highScore}</strong>
            </div>

            <button
              onClick={startGame}
              style={{ background: colors.lime, border: 'none', color: colors.onLime, fontWeight: 700, fontSize: 13, padding: '12px 24px', borderRadius: 6, cursor: 'pointer', letterSpacing: 0.5 }}
            >
              {T.mixTrainer.game5ColorMeaningGame.empezar}
            </button>
          </div>
        </div>
      </div>
    )
  }

  if (screen === 'gameover') {
    return (
      <div style={{ minHeight: '100vh', background: colors.bg, fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: colors.text, padding: '28px 24px 40px', boxSizing: 'border-box' }}>
        <div style={{ maxWidth: 560, margin: '0 auto' }}>
          <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 20 }}>{T.mixTrainer.game5ColorMeaningGame.queSignificaElColor}</div>
          <div style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: 24, textAlign: 'center' }}>
            <div style={{ fontSize: 18, fontWeight: 700, color: colors.text, marginBottom: 16 }}>{T.mixTrainer.game5ColorMeaningGame.finDelJuego}</div>
            <div style={{ fontSize: 13, color: colors.textDim }}>{T.mixTrainer.game5ColorMeaningGame.racha2}</div>
            <div style={{ fontSize: 36, fontWeight: 700, marginBottom: 12 }}>{finalStreak}</div>
            <div style={{ fontSize: 12, color: colors.textDim }}>
              {T.mixTrainer.game5ColorMeaningGame.mejorRacha}<strong style={{ color: colors.text }}>{highScore}</strong>
            </div>
            <div style={{ marginTop: 20, display: 'flex', gap: 10, justifyContent: 'center' }}>
              <button
                onClick={startGame}
                style={{ background: colors.lime, border: 'none', color: colors.onLime, fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game5ColorMeaningGame.jugarDeNuevo}
              </button>
              <button
                onClick={() => setScreen('setup')}
                style={{ background: colors.raised, border: `1px solid ${colors.buttonBorder}`, color: colors.text, fontWeight: 700, fontSize: 13, padding: '10px 20px', borderRadius: 6, cursor: 'pointer' }}
              >
                {T.mixTrainer.game5ColorMeaningGame.configuracion}
              </button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div style={{ minHeight: '100vh', background: colors.bg, fontFamily: 'Manrope,Helvetica,Arial,sans-serif', color: colors.text, padding: '28px 24px 40px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 560, margin: '0 auto' }}>
        <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>{T.mixTrainer.game5ColorMeaningGame.queSignificaElColor}</div>
        <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 20 }}>
          {T.mixTrainer.game5ColorMeaningGame.queSignificaEsteColorEn}
        </div>

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <div style={{ fontSize: 12, color: colors.textDim }}>
            {T.mixTrainer.game5ColorMeaningGame.racha}<strong data-streak style={{ color: colors.text, fontSize: 16 }}>{streak}</strong>
          </div>
          {timerSeconds !== null && (
            <div style={{ fontFamily: '"JetBrains Mono",ui-monospace,Consolas,monospace', fontSize: 18, fontWeight: 700, color: colors.text }}>
              {T.mixTrainer.game5ColorMeaningGame.s(timeLeft.toFixed(1))}
            </div>
          )}
          <div style={{ fontSize: 12, color: colors.textDim }}>
            {T.mixTrainer.game5ColorMeaningGame.mejor}<strong style={{ color: colors.text, fontSize: 16 }}>{highScore}</strong>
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
          <div style={{ textAlign: 'center', marginBottom: 24 }}>
            <div data-swatch={question.color.name} style={{ width: 64, height: 64, borderRadius: '50%', background: question.color.hex, margin: '0 auto', border: `2px solid ${colors.dotEdge}` }} />
            <div style={{ fontSize: 12, color: colors.textDim, marginTop: 10 }}>
              {feedback?.timedOut ? T.mixTrainer.game5ColorMeaningGame.seAcaboElTiempo : T.mixTrainer.game5ColorMeaningGame.elegiQueSignifica}
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 10, marginBottom: 18 }}>
            {order.map((option) => {
              const isMarked = marked === option.name
              const isRight = option.name === question.color.name
              let border = isMarked ? colors.limeEdge : colors.buttonBorder
              let bg = isMarked ? colors.selected : colors.raised
              const verdict = feedback && (isRight || isMarked) ? isRight : null
              if (verdict !== null) border = bg = colors.selected
              return (
                <button
                  key={option.name}
                  data-option={option.name}
                  aria-pressed={isMarked}
                  onClick={() => choose(option.name)}
                  disabled={!!feedback}
                  style={{
                    padding: '14px 6px',
                    borderRadius: 6,
                    border: `1px solid ${border}`,
                    background: bg,
                    color: colors.text,
                    fontWeight: 700,
                    fontSize: 13,
                    cursor: feedback ? 'default' : 'pointer',
                    opacity: 1, // the answer is what the game teaches: never dimmed like a disabled control
                    outline: verdict === null ? 'none' : `2px ${verdict ? 'solid' : 'dashed'} ${colors.text}`,
                  }}
                >
                  {meaningLabel(option)}
                  {verdict !== null && <div><Verdict ok={verdict}>{verdict ? T.mixTrainer.game5ColorMeaningGame.correcta : T.mixTrainer.game5ColorMeaningGame.incorrecta}</Verdict></div>}
                  {option.camelot && <div style={{ fontSize: 10.5, fontWeight: 600, opacity: 0.7 }}>{T.mixTrainer.game5ColorMeaningGame.camelot(option.camelot)}</div>}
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
              {T.mixTrainer.game5ColorMeaningGame.confirmar}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
