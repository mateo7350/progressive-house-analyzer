// Whether this window is writing into Rekordbox right now. Every write goes through `writingRekordbox`, so that nothing
// says «up to date» before it has finished.
import { useSyncExternalStore } from 'react'

let running = 0
const listeners = new Set<() => void>()
const change = (by: number): void => { running += by; for (const listener of listeners) listener() }
const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener) } }

export async function writingRekordbox<T>(write: Promise<T>): Promise<T> {
  change(1)
  try { return await write } finally { change(-1) }
}

export const useRekordboxWriting = (): boolean => useSyncExternalStore(subscribe, () => running > 0)
