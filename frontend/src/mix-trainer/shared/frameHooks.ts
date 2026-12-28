// What the six games share besides their frame: leaving, the clock, the keys and how seconds are written.
import { createContext, useEffect, useRef } from 'react'
import { T } from '../../texts'

/** «‹ Entrenamiento»: back to the menu of games (MixTrainerApp provides it). */
export const TrainerExit = createContext<() => void>(() => {})

/** «9,1 s». */
export const seconds = (value: number): string => T.mixTrainer.frame.s(value.toFixed(1).replace('.', ','))

/** Calls `onTick` every 100 ms while `running`. It starts once the question has been painted, and starts over when
 *  `question` changes. What a tick does (and when time is up) belongs to each game. */
export function useClock(running: boolean, question: unknown, onTick: () => void): void {
  const tick = useRef(onTick)
  tick.current = onTick
  useEffect(() => {
    if (!running) return
    let interval = 0
    let frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => { interval = window.setInterval(() => tick.current(), 100) })
    })
    return () => {
      cancelAnimationFrame(frame)
      clearInterval(interval)
    }
  }, [running, question])
}

/** Arrows move the mark of an overview (with Shift, in big steps) and Enter confirms it, for playing without a mouse. */
export function useMarkKeys(enabled: boolean, onStep: (direction: 1 | -1, big: boolean) => void, onEnter: () => void): void {
  const handlers = useRef({ onStep, onEnter })
  handlers.current = { onStep, onEnter }
  useEffect(() => {
    if (!enabled) return
    function onKey(e: KeyboardEvent) {
      const on = e.target instanceof HTMLElement ? e.target.tagName : ''
      if (on === 'INPUT' || on === 'SELECT') return
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
        e.preventDefault()
        handlers.current.onStep(e.key === 'ArrowRight' ? 1 : -1, e.shiftKey)
      } else if (e.key === 'Enter' && on !== 'BUTTON' && !e.repeat) {
        // the same key press must not reach the button that takes the focus with the result
        e.preventDefault()
        handlers.current.onEnter()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [enabled])
}
