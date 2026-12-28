// The frame of the six games: the title always in the same place with «‹ Entrenamiento» before it, and under it, while
// playing, the lives or points on the left, the clock on the right and the time bar below.
import { useContext, type ReactNode } from 'react'
import { ChevronLeft, Heart } from 'lucide-react'
import { Button } from '../../app/ui/Button'
import { T } from '../../texts'
import { seconds, TrainerExit } from './frameHooks'

export default function GameFrame({ title, width, children }: { title: string; width?: number; children: ReactNode }) {
  const exit = useContext(TrainerExit)
  return (
    <div className="pha-game">
      <header className="pha-game-head">
        <Button kind="text" onClick={exit}>
          <ChevronLeft size={16} aria-hidden />
          {T.mixTrainer.frame.entrenamiento}
        </Button>
        <h1>{title}</h1>
      </header>
      <div style={width ? { maxWidth: width, margin: '0 auto' } : undefined}>{children}</div>
    </div>
  )
}

/** `time` null: no time limit, so no clock and no bar. */
export function Status({ children, time, total, low }: { children: ReactNode; time?: number | null; total?: number | null; low?: number }) {
  const timed = time != null && total != null
  return (
    <div style={{ marginBottom: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, minHeight: 30, marginBottom: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>{children}</div>
        {timed && <div data-clock className="pha-game-clock">{seconds(time)}</div>}
      </div>
      {timed && (
        <div className="pha-game-bar">
          <div data-low={time <= (low ?? total * 0.3) || undefined} style={{ width: `${Math.max(0, (time / total) * 100)}%` }} />
        </div>
      )}
    </div>
  )
}

/** «Puntos 3», «Racha 5». */
export function Count({ label, value, ...rest }: { label: string; value: number; 'data-streak'?: boolean; 'data-points'?: boolean }) {
  return (
    <span className="pha-game-count">
      {label} <strong {...rest}>{value}</strong>
    </span>
  )
}

export function Lives({ left, total }: { left: number; total: number }) {
  return (
    <span data-lives={left} role="img" aria-label={T.mixTrainer.frame.vidasQueQuedan(left, total)} style={{ display: 'inline-flex', gap: 5 }}>
      {Array.from({ length: total }, (_, i) => (
        <Heart key={i} size={18} aria-hidden fill="currentColor" className={i < left ? 'pha-game-life' : 'pha-game-life is-lost'} />
      ))}
    </span>
  )
}

/** One question of the setup screen: the chosen answer has a neutral ground and a Lima edge, never a filled one. */
export function Choices<V extends string | number | null>({ label, options, value, onChange, format, hint }: {
  label: string
  options: readonly V[]
  value: V
  onChange: (next: V) => void
  format: (option: V) => string
  hint?: string
}) {
  return (
    <div role="group" aria-label={label} style={{ marginBottom: 20 }}>
      <div className="pha-game-label">{label}</div>
      <div className="pha-game-choices">
        {options.map((option) => (
          <button type="button" key={String(option)} className="pha-game-choice" aria-pressed={value === option} onClick={() => onChange(option)}>
            {format(option)}
          </button>
        ))}
      </div>
      {hint && <div className="pha-game-hint">{hint}</div>}
    </div>
  )
}
