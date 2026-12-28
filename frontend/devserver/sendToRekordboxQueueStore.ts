// Persistent "Enviar a Rekordbox" queue (2026-10-14) - same shape/discipline as analysisQueueStore.ts (point 1 of
// this round's approved design: "mismo patrón que la cola de análisis"). One registryTrackId per item, processed
// strictly one at a time by sendToRekordboxQueueWorker.ts, which shells out to the already-tested
// scripts/rekordbox_writers/send_to_rekordbox_v1.py --apply for each item - this file never touches Rekordbox
// itself, it only tracks state.
//
// The one real difference from the analyze queue: Rekordbox being OPEN is not a failure (send_to_rekordbox_v1.py
// refuses to write while it's open, by design) - it is 'blocked_rekordbox_open', retried automatically on a timer
// (see nextRetryAt below), exactly as markInterrupted keeps an externally-cut analysis as 'queued' rather than
// 'failed'. A real validation refusal (missing rating/color, path gone, duplicate, playlist folder missing) is a
// genuine 'failed' - never silently retried forever.
//
// Two kinds of state, both plain JSON files on disk (mirrors analysisQueueStore.ts's own split):
//   - the QUEUE document (data/send_to_rekordbox_queue.json by default).
//   - the LOCK document (data/send_to_rekordbox_queue.lock.json by default), PID-stamped, recovered on startup the
//     same way (never killed/trusted by name).
import { existsSync, readFileSync, writeFileSync, unlinkSync, mkdirSync } from 'node:fs'
import { dirname } from 'node:path'
import { T } from '../src/texts'

type SendQueueItemStatus = 'queued' | 'running' | 'blocked_rekordbox_open' | 'done' | 'failed'

export interface SendQueueItem {
  id: string
  registryTrackId: string
  label: string
  status: SendQueueItemStatus
  error?: string | null
  addedAt: string
  /** Only meaningful while status === 'blocked_rekordbox_open': the next tick() won't retry this item before this
   * timestamp - avoids hammering send_to_rekordbox_v1.py (and re-opening/closing master.db) every single tick
   * while the user is still working in Rekordbox. */
  nextRetryAt?: string | null
  /** Populated on markDone() from the script's own readback_after_commit entry for this track. */
  contentId?: string | null
  finishedAt?: string | null
  /** Non-fatal: the Rekordbox write itself passed (contentId above is real) but updating the Registry's own
   * "sent_pending_analysis" status afterwards failed (send_to_rekordbox_v1.py's exit code 2 case) - surfaced so
   * it is never silently swallowed, without treating an already-successful Rekordbox write as a failure. */
  registryUpdateWarning?: string | null
}

export interface SendQueueDocument {
  schemaVersion: 1
  paused: boolean
  items: SendQueueItem[]
}

export interface SendQueueLockDocument {
  pid: number
  itemId: string
  acquiredAt: string
}

export function emptySendQueue(): SendQueueDocument {
  return { schemaVersion: 1, paused: true, items: [] }
}

/** Appends `newItems`, skipping any whose registryTrackId already has a 'queued'/'running'/'blocked_rekordbox_open'
 * entry - re-importing the exact same track twice (or the automatic queue racing a manual retry) never duplicates
 * a pending send. A 'done'/'failed' entry for the same id is NOT a duplicate - re-adding it is how a manual
 * re-send is expressed, same convention as the analyze queue's own addItems. */
export function addSendItems(doc: SendQueueDocument, newItems: Array<Omit<SendQueueItem, 'status' | 'addedAt'>>, now: () => string): SendQueueDocument {
  const pending = new Set(
    doc.items.filter((i) => i.status === 'queued' || i.status === 'running' || i.status === 'blocked_rekordbox_open').map((i) => i.registryTrackId),
  )
  const added: SendQueueItem[] = []
  for (const item of newItems) {
    if (pending.has(item.registryTrackId)) continue
    pending.add(item.registryTrackId)
    added.push({ ...item, status: 'queued', addedAt: now() })
  }
  return { ...doc, items: [...doc.items, ...added] }
}

/** The one item that should run next: paused -> nothing; otherwise the first 'queued' item in order, or else the
 * first 'blocked_rekordbox_open' item whose nextRetryAt has already passed - never a blocked item still waiting
 * out its own retry timer. */
export function nextRunnable(doc: SendQueueDocument, now: () => string): SendQueueItem | null {
  if (doc.paused) return null
  const nowMs = Date.parse(now())
  return (
    doc.items.find((i) => i.status === 'queued') ??
    doc.items.find((i) => i.status === 'blocked_rekordbox_open' && (!i.nextRetryAt || Date.parse(i.nextRetryAt) <= nowMs)) ??
    null
  )
}

function withItem(doc: SendQueueDocument, id: string, patch: Partial<SendQueueItem>): SendQueueDocument {
  return { ...doc, items: doc.items.map((i) => (i.id === id ? { ...i, ...patch } : i)) }
}

export function markRunning(doc: SendQueueDocument, id: string): SendQueueDocument {
  return withItem(doc, id, { status: 'running', error: null })
}

export function markDone(doc: SendQueueDocument, id: string, result: { contentId?: string | null; finishedAt?: string | null; registryUpdateWarning?: string | null } = {}): SendQueueDocument {
  return withItem(doc, id, { status: 'done', error: null, nextRetryAt: null, ...result })
}

export function markFailed(doc: SendQueueDocument, id: string, error: string): SendQueueDocument {
  return withItem(doc, id, { status: 'failed', error, nextRetryAt: null })
}

/** Rekordbox was open when this item tried to run - never a failure (see this file's own header). `retryAt` is an
 * ISO timestamp the caller computed (now + the retry interval); nextRunnable() won't pick this item again before
 * then. */
export function markBlockedRekordboxOpen(doc: SendQueueDocument, id: string, retryAt: string): SendQueueDocument {
  return withItem(doc, id, { status: 'blocked_rekordbox_open', error: T.server.sendToRekordboxQueueStore.rekordboxEstaAbiertoCerraloPara, nextRetryAt: retryAt })
}

export function resumeQueue(doc: SendQueueDocument): SendQueueDocument {
  return { ...doc, paused: false }
}

/** Retries exactly one failed (or still-blocked, if the user wants to force it sooner) item - never the whole
 * queue. */
export function retryItem(doc: SendQueueDocument, id: string): SendQueueDocument {
  return withItem(doc, id, { status: 'queued', error: null, nextRetryAt: null })
}

/** "Cancelar" (point 3 of this round's design): only ever a 'queued' or already-finished/blocked item - this is
 * the ONLY removal path, and it only ever touches an item that has not written anything to Rekordbox yet (or
 * already has, for 'done', where cancelling is really just clearing it from the visible list, same as the analyze
 * queue's "Quitar"). A 'running' item is refused (removed:false) - there is no "stop" for this queue: unlike a
 * long analysis, one send_to_rekordbox_v1.py call is short, and killing it mid-write is exactly the kind of
 * half-written state this whole script is built to avoid (all-or-nothing commit, pre-commit readback, rollback
 * script) - better to let the one in-flight call finish than to interrupt a live Rekordbox write. */
export function removeItem(doc: SendQueueDocument, id: string): { doc: SendQueueDocument; removed: boolean } {
  const item = doc.items.find((i) => i.id === id)
  if (!item || item.status === 'running') return { doc, removed: false }
  return { doc: { ...doc, items: doc.items.filter((i) => i.id !== id) }, removed: true }
}

/** Runs once when the server starts - identical PID-checked recovery to analysisQueueStore.reconcileOnStartup:
 * an orphaned lock whose owner PID is dead sends the 'running' item back to 'queued' (never 'failed' - the
 * process dying mid-send says nothing about whether the send itself was valid). Whatever was waiting to be sent keeps
 * going: importing it was the approval, and a track must not stay stuck because PHA was closed while it waited. */
export function reconcileOnStartup(doc: SendQueueDocument, lock: SendQueueLockDocument | null, isPidAlive: (pid: number) => boolean): { doc: SendQueueDocument; releaseLock: boolean } {
  const orphaned = lock !== null && !isPidAlive(lock.pid)
  const cut = orphaned && doc.items.find((i) => i.id === lock.itemId)?.status === 'running'
  const next = cut ? withItem(doc, lock.itemId, { status: 'queued', error: null }) : doc
  const waiting = next.items.some((i) => i.status === 'queued' || i.status === 'blocked_rekordbox_open')
  return { doc: { ...next, paused: !waiting }, releaseLock: orphaned }
}

/** What the screen needs about each item besides its state: the playlist it is going to and, when it failed, whether its
 * file is gone. ``lookup`` reads PHA's registry; nothing here is saved. */
export function withDestinations(
  doc: SendQueueDocument,
  lookup: (registryTrackId: string) => { playlist: string | null; audioPath: string | null } | null,
  exists: (path: string) => boolean,
) {
  return {
    ...doc,
    items: doc.items.map((i) => {
      const found = lookup(i.registryTrackId)
      return { ...i, playlist: found?.playlist ?? null, fileMissing: i.status === 'failed' && !!found?.audioPath && !exists(found.audioPath) }
    }),
  }
}

// ---------------------------------------------------------------------- I/O wrappers (always given an explicit
// path by the caller in tests - a tempdir, never data/; the real server passes the real data/ paths at runtime).

export function loadQueueDoc(path: string): SendQueueDocument {
  if (!existsSync(path)) return emptySendQueue()
  try {
    const parsed = JSON.parse(readFileSync(path, 'utf-8')) as Record<string, unknown> | null
    if (parsed && typeof parsed === 'object' && Array.isArray(parsed.items)) return parsed as unknown as SendQueueDocument
  } catch {
    // corrupt/truncated - treated the same as "no queue yet", never thrown further.
  }
  return emptySendQueue()
}

export function saveQueueDocAtomic(path: string, doc: SendQueueDocument): void {
  mkdirSync(dirname(path), { recursive: true })
  const tmp = `${path}.tmp`
  writeFileSync(tmp, JSON.stringify(doc, null, 2), 'utf-8')
  const { renameSync } = require('node:fs') as typeof import('node:fs')
  renameSync(tmp, path)
}

export function readLock(path: string): SendQueueLockDocument | null {
  if (!existsSync(path)) return null
  try {
    const parsed = JSON.parse(readFileSync(path, 'utf-8')) as Record<string, unknown> | null
    if (parsed && typeof parsed.pid === 'number' && typeof parsed.itemId === 'string') return parsed as unknown as SendQueueLockDocument
  } catch {
    // a corrupt lock file is treated as "no lock".
  }
  return null
}

export function writeLockAtomic(path: string, lock: SendQueueLockDocument): void {
  mkdirSync(dirname(path), { recursive: true })
  const tmp = `${path}.tmp`
  writeFileSync(tmp, JSON.stringify(lock, null, 2), 'utf-8')
  const { renameSync } = require('node:fs') as typeof import('node:fs')
  renameSync(tmp, path)
}

export function removeLock(path: string): void {
  try {
    unlinkSync(path)
  } catch {
    // already gone - fine.
  }
}

/** True if a process with this PID exists right now - checked by PID, never by name (same rule as every other
 * process check in this codebase). */
export function isPidAlive(pid: number): boolean {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}
