// The voice questions of a track: adjacent stretches that are in the same situation are ONE card ("son 3 tramos seguidos") -
// answering it answers all of them, and «uno por uno» splits it back. Questions come in time order. Nothing here decides an answer.
import type { DudaKind, DudaQuestion } from './reviewLogic'
import { T } from '../texts'

export interface QueueItem {
  /** Stable while the question stays open: the id of its first question ("grp:" + that id for a group). */
  id: string
  kind: DudaKind
  /** The backend questions this card answers - one, or several adjacent voice stretches. */
  questions: DudaQuestion[]
  startSeconds: number | null
  endSeconds: number | null
}

/** Two voice stretches are "seguidos" when the second starts where the first ends (half a second of slack) and both are in the same state. */
const ADJACENT_SLACK_SECONDS = 0.5

export function groupId(first: DudaQuestion): string { return T.prepare.questionQueue.grp(first.id) }

/** ``splitGroups``: ids (groupId) the person asked to see "uno por uno". */
export function buildQueue(questions: readonly DudaQuestion[], splitGroups: ReadonlySet<string> = new Set()): QueueItem[] {
  const sorted = [...questions].sort((a, b) => (a.seconds ?? Infinity) - (b.seconds ?? Infinity))
  const items: QueueItem[] = []
  let run: DudaQuestion[] = []
  const flushRun = () => {
    if (run.length === 0) return
    const first = run[0]!
    const grouped = run.length > 1 && !splitGroups.has(groupId(first))
    if (grouped) items.push({ id: groupId(first), kind: 'voz', questions: run, startSeconds: first.seconds, endSeconds: run[run.length - 1]!.endSeconds ?? null })
    else for (const q of run) items.push({ id: q.id, kind: 'voz', questions: [q], startSeconds: q.seconds, endSeconds: q.endSeconds ?? null })
    run = []
  }
  for (const q of sorted) {
    if (q.kind !== 'voz') { flushRun(); items.push({ id: q.id, kind: q.kind, questions: [q], startSeconds: q.seconds, endSeconds: q.endSeconds ?? null }); continue }
    const prev = run[run.length - 1]
    const adjacent = prev && prev.endSeconds !== undefined && q.seconds !== null && Math.abs(q.seconds - prev.endSeconds) <= ADJACENT_SLACK_SECONDS && prev.currentVocal === q.currentVocal
    if (prev && !adjacent) flushRun()
    run.push(q)
  }
  flushRun()
  // vocal runs were pushed when they ended: put every card back in time order
  items.sort((a, b) => (a.startSeconds ?? Infinity) - (b.startSeconds ?? Infinity))
  return items
}
