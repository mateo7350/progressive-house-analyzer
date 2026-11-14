// Persistent ANALYZE queue (2026-10-07) - replaces the browser-side loop UnanalyzedTracksSection.tsx used to run
// ("Analizar todos"), and is now also what the lone "Analyze" button goes through (point 6: ONE shared queue, so
// two tabs or two clicks can never start two analyses at once - Melody alone uses ~4GB and nothing stops a second
// one competing for it under the old per-tab design).
//
// Two kinds of state, both plain JSON files on disk (never inside data/track_registry.json - this is pipeline
// infrastructure, not Registry data):
//   - the QUEUE document (data/analysis_queue.json by default): the ordered list of tracks and their status -
//     survives a server restart, a crash, a power cut.
//   - the LOCK document (data/analysis_queue.lock.json by default): which OS process currently owns "running the
//     next item", stamped with its real PID - not an in-memory flag, so it still works across the server's own
//     restarts and even across two separate server processes on different ports (this session routinely ran more
//     than one at once for testing).
//
// Every function here is PURE (plain objects in, plain objects out) except the loadX/saveX/isPidAlive I/O
// wrappers at the bottom - the pure half is what the tests actually exercise; the I/O half is a thin shell
// around it, tested too but always against a tempdir, never data/.
import { existsSync, readFileSync, writeFileSync, unlinkSync } from 'node:fs'
import { dirname } from 'node:path'
import { mkdirSync } from 'node:fs'

export type QueueItemStatus = 'queued' | 'running' | 'done' | 'failed'

export interface QueueItem {
  id: string
  audioPath: string
  sourceUrl?: string | null
  label: string
  /** Mirrors analyze_new_library_track_v1.py's own --force flag (ReviewSection.tsx's "Reanalizar") - forces every
   * stage to redo past its own cache; never set for a plain "never analyzed" track, which has nothing to force
   * past anyway. */
  force?: boolean
  status: QueueItemStatus
  error?: string | null
  addedAt: string
  /** Set only when reconcileOnStartup() recovers this item from an orphaned lock - informational, never read
   * back into any decision (the item is 'queued' again regardless, exactly as if it had never run). */
  interruptedNote?: string | null
  /** Populated on markDone() from analyze_new_library_track_v1.py's own summary.json - lets the compat /status
   * route (old per-run callers: the lone "Analyze" button, the batch dialog, re-analyze) answer with the same
   * shape it always did, now backed by the shared queue instead of a one-off execFile per request. */
  trackId?: string | null
  outputDir?: string | null
  finishedAt?: string | null
}

export interface QueueDocument {
  schemaVersion: 1
  paused: boolean
  items: QueueItem[]
}

export interface LockDocument {
  pid: number
  itemId: string
  acquiredAt: string
}

export function emptyQueue(): QueueDocument {
  return { schemaVersion: 1, paused: true, items: [] }
}

/** Appends `newItems`, skipping any whose audioPath (normalized by the caller-supplied `normalizePath`) already
 * has a 'queued' or 'running' entry - a second "Analizar todos" (or a second click on the lone "Analyze" button
 * for the same track) never duplicates a track already waiting its turn. A 'done'/'failed' entry for the same
 * path is NOT treated as a duplicate - re-adding it is exactly how a retry/re-analyze is expressed. */
export function addItems(doc: QueueDocument, newItems: Array<Omit<QueueItem, 'status' | 'addedAt'>>, normalizePath: (p: string) => string, now: () => string): QueueDocument {
  const pending = new Set(doc.items.filter((i) => i.status === 'queued' || i.status === 'running').map((i) => normalizePath(i.audioPath)))
  const added: QueueItem[] = []
  for (const item of newItems) {
    const key = normalizePath(item.audioPath)
    if (pending.has(key)) continue
    pending.add(key)
    added.push({ ...item, status: 'queued', addedAt: now() })
  }
  return { ...doc, items: [...doc.items, ...added] }
}

/** The one item that should run next, or null if the queue is paused or has nothing queued - callers never run
 * an item without checking this first (point 1: paused really means nothing new starts). */
export function nextRunnable(doc: QueueDocument): QueueItem | null {
  if (doc.paused) return null
  return doc.items.find((i) => i.status === 'queued') ?? null
}

function withItem(doc: QueueDocument, id: string, patch: Partial<QueueItem>): QueueDocument {
  return { ...doc, items: doc.items.map((i) => (i.id === id ? { ...i, ...patch } : i)) }
}

export function markRunning(doc: QueueDocument, id: string): QueueDocument {
  return withItem(doc, id, { status: 'running', error: null })
}
export function markDone(doc: QueueDocument, id: string, result: { trackId?: string | null; outputDir?: string | null; finishedAt?: string | null } = {}): QueueDocument {
  return withItem(doc, id, { status: 'done', error: null, ...result })
}
export function markFailed(doc: QueueDocument, id: string, error: string): QueueDocument {
  return withItem(doc, id, { status: 'failed', error })
}
/** Point 5 ("un tema interrumpido se retoma, no se marca fallido"): back to 'queued', not 'failed' - the
 * orchestrator's own per-stage caching (beat_clock.json etc.) is what actually makes the re-run cheap, this just
 * stops the queue from treating an external kill as a real analysis failure. */
export function markInterrupted(doc: QueueDocument, id: string, note: string): QueueDocument {
  return withItem(doc, id, { status: 'queued', error: null, interruptedNote: note })
}
export function pauseQueue(doc: QueueDocument): QueueDocument {
  return { ...doc, paused: true }
}
export function resumeQueue(doc: QueueDocument): QueueDocument {
  return { ...doc, paused: false }
}
/** Retries exactly one failed item - never the whole queue (point 5: "se puede reintentar solo ese"). */
export function retryItem(doc: QueueDocument, id: string): QueueDocument {
  return withItem(doc, id, { status: 'queued', error: null })
}

/** "Quitar un tema de la cola" - only ever a 'queued' (not yet started) or already-finished ('done'/'failed')
 * item: no process is involved, so this is always safe, pure data removal. A 'running' item is refused (returns
 * `doc` unchanged, `removed: false`) - stopping a live process is the worker's own stop(), never this. */
export function removeItem(doc: QueueDocument, id: string): { doc: QueueDocument; removed: boolean } {
  const item = doc.items.find((i) => i.id === id)
  if (!item || item.status === 'running') return { doc, removed: false }
  return { doc: { ...doc, items: doc.items.filter((i) => i.id !== id) }, removed: true }
}

/** Runs once when the server starts (point 6: always ends up paused, point 1: PID-checked lock recovery, never
 * killing anything by name - this only ever READS whether a PID is alive, never signals it).
 *
 * - No lock file at all: nothing to recover, queue just gets forced to paused.
 * - Lock file present, owner PID still alive (`isPidAlive`): leave the lock and the 'running' item exactly as
 *   they are - another process (or this same one, mid-restart race) genuinely still owns it; the caller must
 *   not start a second runner against the same lock.
 * - Lock file present, owner PID dead: the real orphan-lock case (point 1's required test) - the lock is
 *   released, and if the locked item is still 'running' in the queue, it goes back to 'queued' via
 *   markInterrupted (not 'failed'), carrying a human-readable note of what was found. */
export function reconcileOnStartup(doc: QueueDocument, lock: LockDocument | null, isPidAlive: (pid: number) => boolean): { doc: QueueDocument; releaseLock: boolean } {
  let next: QueueDocument = { ...doc, paused: true }
  if (lock === null) return { doc: next, releaseLock: false }
  if (isPidAlive(lock.pid)) return { doc: next, releaseLock: false }
  const item = next.items.find((i) => i.id === lock.itemId)
  if (item && item.status === 'running') {
    next = markInterrupted(next, lock.itemId, `PID ${lock.pid} (dueño del lock desde ${lock.acquiredAt}) ya no existe - se retoma, no se marca como fallido.`)
  }
  return { doc: next, releaseLock: true }
}

// ---------------------------------------------------------------------- I/O wrappers (always given an explicit
// path by the caller in tests - a tempdir, never data/; the real server passes the real data/ paths at runtime).

export function loadQueueDoc(path: string): QueueDocument {
  if (!existsSync(path)) return emptyQueue()
  try {
    const parsed = JSON.parse(readFileSync(path, 'utf-8')) as Record<string, unknown> | null
    if (parsed && typeof parsed === 'object' && Array.isArray(parsed.items)) return parsed as unknown as QueueDocument
  } catch {
    // corrupt/truncated (e.g. a crash mid previous write, before this file's own atomic save existed) - treated
    // the same as "no queue yet", never thrown further.
  }
  return emptyQueue()
}

export function saveQueueDocAtomic(path: string, doc: QueueDocument): void {
  mkdirSync(dirname(path), { recursive: true })
  const tmp = `${path}.tmp`
  writeFileSync(tmp, JSON.stringify(doc, null, 2), 'utf-8')
  const { renameSync } = require('node:fs') as typeof import('node:fs')
  renameSync(tmp, path)
}

export function readLock(path: string): LockDocument | null {
  if (!existsSync(path)) return null
  try {
    const parsed = JSON.parse(readFileSync(path, 'utf-8')) as Record<string, unknown> | null
    if (parsed && typeof parsed.pid === 'number' && typeof parsed.itemId === 'string') return parsed as unknown as LockDocument
  } catch {
    // a corrupt lock file is treated as "no lock" - reconcileOnStartup's lock===null branch covers it, so a
    // half-written lock (same crash window as the queue doc itself) never wedges the queue shut forever.
  }
  return null
}

export function writeLockAtomic(path: string, lock: LockDocument): void {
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
    // already gone - fine, removing an absent lock is a no-op, not an error.
  }
}

/** True if a process with this PID exists right now - checked by PID, never by name (per this session's
 * standing rule): `process.kill(pid, 0)` sends no signal, it only asks the OS "does this PID exist and can I
 * see it", on Windows too (Node maps it to the OS's own process-existence check). */
export function isPidAlive(pid: number): boolean {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}
