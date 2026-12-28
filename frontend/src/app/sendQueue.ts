// PHA's queue of tracks to send to Rekordbox, asked for once for everything that shows it (the bar at the foot and a
// playlist's line), so the two never say different things.
import { useSyncExternalStore } from 'react'
import { apiTry } from '../api/client'
import { SendQueueSchema, type SendQueueStatus } from '../api/phaSchemas'

const POLL_MS = 2000
let queue: SendQueueStatus | null = null
let timer = 0
const listeners = new Set<() => void>()

/** The answer to an action on the queue does not say which playlist each track goes to: what was known stays. */
export function setSendQueue(next: SendQueueStatus): void {
  const known = new Map(queue?.items.map((i) => [i.id, i]))
  queue = { ...next, items: next.items.map((i) => ({ ...known.get(i.id), ...i })) }
  for (const listener of listeners) listener()
}

const poll = (): void => { void apiTry('/api/tracks/send-queue', SendQueueSchema).then((r) => { if (r.ok) setSendQueue(r.data) }) }

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  if (listeners.size === 1) { poll(); timer = window.setInterval(poll, POLL_MS) }
  return () => {
    listeners.delete(listener)
    if (listeners.size === 0) window.clearInterval(timer)
  }
}

export const useSendQueue = (): SendQueueStatus | null => useSyncExternalStore(subscribe, () => queue)
