// The player, the keys and the frame clock that the two «Producción» games share.
import { useCallback, useEffect, useRef, useState } from 'react'
import { Equipo } from '../sound/rondas'
import { claimPlayback, releasePlayback } from '../../../discover/audioPlaybackRegistry'

/** A state with many fields, changed a few at a time; `now` always holds what is on screen, for clocks and promises. */
export function useFields<S extends object>(initial: () => S): [S, (patch: Partial<S>) => void, { current: S }] {
  const [state, setState] = useState(initial)
  const now = useRef(state)
  now.current = state
  const patch = useCallback((changes: Partial<S>) => setState((prev) => ({ ...prev, ...changes })), [])
  return [state, patch, now]
}

/** One player per game: made at the first click (the browser lets nothing sound before), silenced and closed on leaving.
 *  `turn` goes up whenever what is being waited for stops being wanted; `onSilence` runs when the tab is hidden or
 *  another player of the app takes over. */
export function usePlayer(onSilence: () => void) {
  const player = useRef<Equipo | null>(null)
  const turn = useRef(0)
  const alive = useRef(true)
  const silence = useRef(onSilence)
  silence.current = onSilence
  const stop = useRef(() => silence.current())

  const sound = useCallback((): Equipo => {
    const q = (player.current ??= new Equipo())
    claimPlayback(stop.current)
    void q.c.resume()
    return q
  }, [])

  useEffect(() => {
    alive.current = true
    const onVisibility = (): void => { if (document.hidden) silence.current() }
    document.addEventListener('visibilitychange', onVisibility)
    const stopThis = stop.current
    return () => {
      alive.current = false
      turn.current++
      document.removeEventListener('visibilitychange', onVisibility)
      releasePlayback(stopThis)
      const q = player.current
      player.current = null
      if (q) {
        q.calla()
        void q.c.close()
      }
    }
  }, [])

  return { player, sound, turn, alive }
}

/** Keys of a round. A button touched with the mouse lets go of the focus, so Enter keeps answering and going on; with
 *  the keyboard, Tab, Enter and space work as on any button. */
export function useRoundKeys(playing: boolean, onKey: (key: string) => void): void {
  const handler = useRef(onKey)
  handler.current = onKey
  useEffect(() => {
    if (!playing) return
    const onDown = (e: KeyboardEvent): void => {
      if (e.ctrlKey || e.metaKey || e.altKey) return
      const key = e.key.toLowerCase()
      // Enter on a focused button or link is that button's own
      if (key === 'enter' && (e.repeat || (e.target instanceof Element && e.target.closest('button,a')))) return
      handler.current(key)
    }
    const onClick = (e: MouseEvent): void => {
      const button = e.detail > 0 && e.target instanceof Element ? e.target.closest<HTMLButtonElement>('[data-round] button') : null
      button?.blur()
    }
    window.addEventListener('keydown', onDown)
    window.addEventListener('click', onClick)
    return () => {
      window.removeEventListener('keydown', onDown)
      window.removeEventListener('click', onClick)
    }
  }, [playing])
}

/** Draws on every frame while mounted: the bars show where the loop really is. */
export function useFrame(draw: () => void): void {
  const fn = useRef(draw)
  fn.current = draw
  useEffect(() => {
    let frame = 0
    const tick = (): void => {
      frame = requestAnimationFrame(tick)
      fn.current()
    }
    tick()
    return () => cancelAnimationFrame(frame)
  }, [])
}
