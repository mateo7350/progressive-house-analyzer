// The marking side of one mix: what is asked, the clock, player A, the steps and player B. What a touch or a key does is
// fitPlay's; this only hands it on.
import { useEffect, useRef } from 'react'
import { ArrowRight, TrendingDown, TrendingUp } from '../../../app/ui/icons'
import { T } from '../../../texts'
import CueLegend from '../../shared/CueLegend'
import type { Energia } from './encastre'
import FitDeck from './FitDeck'
import FitPanel from './FitPanel'
import { allBlocks, backToFragments, chooseEnd, closeMenu, confirm, nudge, pick, pickAt, removeFrag, removeMatch, touch, type Play } from './fitPlay'
import type { FitRound } from './fitRounds'
import { corrections } from './fitTell'

const t = T.mixTrainer.fitFragments

export const ENERGY_ICON: Record<Energia, typeof ArrowRight> = { bajar: TrendingDown, mantener: ArrowRight, subir: TrendingUp }

export function RoundHead({ energy, index, total, children }: { energy: Energia; index: number; total: number; children?: React.ReactNode }) {
  const Icon = ENERGY_ICON[energy]
  return (
    <div className="fit-head">
      <span className="fit-ask"><Icon aria-hidden /><span>{t.pide[energy]}</span></span>
      <span className="fit-count">{t.mezclaDe[0]}<strong>{index}</strong>{t.mezclaDe[1]}{total}</span>
      {children}
    </div>
  )
}

const clockText = (seconds: number): string => {
  const s = Math.max(0, Math.ceil(seconds))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

interface Props {
  item: FitRound
  index: number
  total: number
  play: Play
  /** Seconds left and the whole time; null without a clock. */
  time: { left: number; of: number } | null
  onPlay: (change: (play: Play) => Play) => void
  onEvaluate: () => void
}

/** A press on any of these leaves the loop menu as it is. */
const KEEPS_MENU = ['.cdj-overview-canvas', '[data-mark-strip]', '.fit-pop', '[data-block]'].join()

export default function FitBoard({ item, index, total, play, time, onPlay, onEvaluate }: Props) {
  const { ronda, a, b } = item
  const fixes = corrections(ronda, play)

  const handler = useRef(onPlay)
  handler.current = onPlay
  const menuRef = useRef(play.menu)
  menuRef.current = play.menu
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (menuRef.current) handler.current((f) => closeMenu(f))
        return
      }
      const d = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0
      if (!d || (e.target instanceof Element && e.target.closest('input, select'))) return
      e.preventDefault()
      handler.current((f) => nudge(ronda, f, d))
    }
    // a click anywhere else closes the loop menu
    const onDown = (e: PointerEvent) => {
      if (menuRef.current && !(e.target instanceof Element && e.target.closest(KEEPS_MENU))) handler.current((f) => closeMenu(f))
    }
    // a button touched with the mouse lets go of the focus, so the arrows keep moving the mark
    const onClick = (e: MouseEvent) => {
      const button = e.detail > 0 && e.target instanceof Element ? e.target.closest('button') : null
      if (button instanceof HTMLButtonElement) button.blur()
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('pointerdown', onDown)
    window.addEventListener('click', onClick)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('pointerdown', onDown)
      window.removeEventListener('click', onClick)
    }
  }, [ronda])

  const focusLater = (find: () => HTMLElement | null) => setTimeout(() => find()?.focus(), 30)
  const onPick = (id: string, byKeyboard: boolean) => {
    onPlay((f) => pick(ronda, f, id))
    if (byKeyboard) focusLater(() => document.querySelector<HTMLElement>('.fit-pop [aria-pressed="true"]'))
  }
  const onLoop = (loop: number, byKeyboard: boolean) => {
    const id = play.menu
    onPlay((f) => closeMenu(f, loop))
    if (byKeyboard && allBlocks(ronda, play).some((x) => x.id === id)) focusLater(() => document.querySelector<HTMLElement>(`[data-block="${id}"]`))
  }
  const deck = (esA: boolean) => (
    <FitDeck
      round={ronda}
      track={esA ? a : b}
      esA={esA}
      play={play}
      fixes={fixes}
      onTouch={(at, phase) => onPlay((f) => (f.step === 'mezcla' ? (phase === 'down' ? pickAt(ronda, f, esA, at) : f) : touch(ronda, f, esA, at, phase)))}
      onLoop={onLoop}
    />
  )
  const low = time !== null && time.left < time.of * 0.3

  return (
    <div className="fit-play">
      <RoundHead energy={ronda.que} index={index} total={total}>
        {time && <span className="pha-game-clock" role="timer" data-clock>{clockText(time.left)}</span>}
      </RoundHead>
      {time && (
        <div className="pha-game-bar fit-time">
          <div data-low={low || undefined} style={{ width: `${Math.max(0, (time.left / time.of) * 100)}%` }} />
        </div>
      )}
      <div className="fit-booth">
        {deck(true)}
        <FitPanel
          round={ronda}
          play={play}
          fixes={fixes}
          onConfirm={() => onPlay((f) => confirm(ronda, f))}
          onBack={() => onPlay(backToFragments)}
          onEvaluate={onEvaluate}
          onCorrection={(c) => onPlay((f) => ({ ...f, cor: f.cor === c.id ? -1 : c.id, ...(c.esA ? { focusA: c.en } : { focusB: c.en }) }))}
          onEnd={(k, id, end) => onPlay((f) => chooseEnd(f, k, id, end))}
          onRemove={(k, id) => onPlay((f) => removeFrag(f, k, id))}
          onPick={onPick}
          onUnmatch={(union) => onPlay((f) => removeMatch(f, union))}
        />
        {deck(false)}
      </div>
      <CueLegend />
      <p className="pha-game-hint">{fixes.length ? t.pieCorrecciones : play.step === 'mezcla' ? t.pieMezcla : t.pieMarcar}</p>
    </div>
  )
}
