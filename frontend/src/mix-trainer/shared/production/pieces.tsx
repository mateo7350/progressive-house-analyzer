// What both «Producción» games draw: the list to hear each thing alone, the knob, the header of a round, the pause
// button, the notice while the sound is being made and the card at the end.
import type { ReactNode } from 'react'
import { Pause, Play } from '../../../app/ui/icons'
import { Button } from '../../../app/ui/Button'
import { T } from '../../../texts'

const t = T.mixTrainer.production

export interface ListenItem {
  key: string
  name: string
  /** The section of a knob; parts have none. */
  section?: string
  description: string
  icon: ReactNode
}

/** A click plays it alone, another one stops it. */
export function ListenList({ label, items, playing, onListen }: { label: string; items: ListenItem[]; playing: string; onListen: (key: string) => void }) {
  return (
    <>
      <div className="pha-game-label">{label}</div>
      <div className="pha-prod-listen">
        {items.map((item) => {
          const on = playing === item.key
          const full = item.section ? t.knobName(item.name, item.section) : item.name
          return (
            <button type="button" key={item.key} className="pha-prod-row" aria-pressed={on} aria-label={on ? t.stop(full) : t.listen(full)} onClick={() => onListen(item.key)}>
              {item.icon}
              <span style={{ minWidth: 0 }}>
                <span style={{ display: 'flex', alignItems: 'baseline', gap: 8, fontSize: 13 }}>
                  <b>{item.name}</b>
                  {item.section && <span className="pha-prod-faint">{item.section}</span>}
                </span>
                <span className="pha-prod-dim" style={{ display: 'block' }}>{item.description}</span>
              </span>
            </button>
          )
        })}
      </div>
    </>
  )
}

export function PlayDisc({ playing }: { playing: boolean }) {
  return <span className="pha-prod-disc">{playing ? <Pause aria-hidden /> : <Play aria-hidden />}</span>
}

/** `value` from 0 to 100: the knob's pointer. */
export function Knob({ value, size = 36 }: { value: number; size?: number }) {
  return (
    <svg className="pha-prod-knob" viewBox="0 0 36 36" width={size} height={size} aria-hidden data-knob={Math.round(value)}>
      <path className="track" d="M7.4 28.6A15 15 0 1 1 28.6 28.6" />
      <circle className="body" cx="18" cy="18" r="10" />
      <g style={{ transform: `rotate(${value * 2.7 - 135}deg)` }}>
        <path className="hand" d="M18 9.5v6" />
      </g>
    </svg>
  )
}

/** «Ronda 3 de 10   Aciertos 2». */
export function RoundHeader({ round, total, label, score, bump }: { round: number; total: number; label: string; score: number; bump: boolean }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 16, minHeight: 30, marginBottom: 10 }}>
      <span className="pha-game-count">{t.round} <strong data-number>{round}</strong> {t.of(total)}</span>
      <span className="pha-game-count">{label} <strong key={score} data-points className={bump ? 'pha-prod-bump' : undefined}>{score}</strong></span>
    </div>
  )
}

export function PauseButton({ paused, disabled, onClick }: { paused: boolean; disabled: boolean; onClick: () => void }) {
  return (
    <Button small disabled={disabled} onClick={onClick} style={{ minWidth: 88 }}>
      {paused ? <Play aria-hidden /> : <Pause aria-hidden />}
      {paused ? t.resume : t.pause}
    </Button>
  )
}

export function Building({ failed, onRetry }: { failed: boolean; onRetry: () => void }) {
  if (!failed) return <span className="pha-prod-faint" role="status">{t.building}</span>
  return (
    <span role="alert" style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
      {t.couldNotBuild}
      <Button small onClick={onRetry}>{t.tryAgain}</Button>
    </span>
  )
}

export function FinalCard({ label, score, total, seconds, onAgain, onOptions, children }: {
  label: string
  score: number
  total: number
  seconds: number
  onAgain: () => void
  onOptions: () => void
  children?: ReactNode
}) {
  return (
    <div data-gameover className="pha-game-card pha-prod-rise" style={{ textAlign: 'center' }}>
      <div className="pha-game-label">{label}</div>
      <div style={{ fontSize: 48, fontWeight: 800, lineHeight: 1.1, marginBottom: 6 }}>
        {score} <span className="pha-prod-faint" style={{ fontSize: 22, fontWeight: 800 }}>{t.of(total)}</span>
      </div>
      <div className="pha-prod-faint">{t.perAnswer(seconds)}</div>
      {children}
      <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 22 }}>
        <Button onClick={onAgain} kind="primary">{t.tenMore}</Button>
        <Button onClick={onOptions}>{T.mixTrainer.frame.cambiarOpciones}</Button>
      </div>
    </div>
  )
}

/** Whole seconds per answer, for the card at the end. */
export const perAnswer = (times: number[]): number => (times.length ? Math.round(times.reduce((a, b) => a + b, 0) / times.length) : 0)
