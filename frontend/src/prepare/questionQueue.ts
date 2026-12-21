// The question queue of ONE track: the questions it has open, in time order, shown ONE at a time. Pure logic (no React) so it is tested.
//
// Adjacent voice stretches that are in the same situation are ONE card ("agrupa 3 tramos seguidos"): answering it answers all of them, and
// "Uno por uno" splits it back into its stretches for the case where they are not alike. Nothing here decides an answer.
import type { DudaQuestion, QueueKind } from './reviewLogic'
import { T } from '../texts'

export interface QueueItem {
  /** Stable while the question stays open: the id of its first question ("grp:" + that id for a group). */
  id: string
  kind: QueueKind
  /** The backend questions this card answers - one, or several adjacent voice stretches. A synthetic 'over_limit' card has none. */
  questions: DudaQuestion[]
  startSeconds: number | null
  endSeconds: number | null
}

/** Two voice stretches are "seguidos" when the second starts where the first ends (half a second of slack) and both are in the same state. */
const ADJACENT_SLACK_SECONDS = 0.5

export function groupId(first: DudaQuestion): string { return T.prepare.questionQueue.grp(first.id) }

/** ``splitGroups``: ids (groupId) the person asked to see "uno por uno". ``overLimit``: the track still has more cues than Rekordbox admits. */
export function buildQueue(questions: readonly DudaQuestion[], overLimit: boolean, splitGroups: ReadonlySet<string> = new Set()): QueueItem[] {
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
  // vocal runs were pushed when they ended: put every card back in time order (a run's own questions may interleave with another kind)
  items.sort((a, b) => (a.startSeconds ?? Infinity) - (b.startSeconds ?? Infinity))
  if (overLimit) items.push({ id: 'over_limit', kind: 'over_limit', questions: [], startSeconds: null, endSeconds: null })
  return items
}

/** The card to show after the one that was shown went away (answered): the same position when it still exists, else the last card. */
export function clampIndex(index: number, length: number): number {
  return length === 0 ? 0 : Math.max(0, Math.min(index, length - 1))
}

/** "12 de 34": how far through the whole session you are. ``sessionTotal`` only grows (answers are subtracted from `remaining`, never from it). */
export function overallProgress(sessionTotal: number, remaining: number): { k: number; n: number } {
  const n = Math.max(sessionTotal, remaining)
  return { k: Math.min(n, n - remaining + 1), n }
}

/** "Pregunta 1 de 3 de este tema · 12 de 34". */
export function progressText(indexInTrack: number, cardsInTrack: number, sessionTotal: number, remaining: number): string {
  const { k, n } = overallProgress(sessionTotal, remaining)
  return T.prepare.questionQueue.preguntaDeDeEsteTema(indexInTrack + 1, cardsInTrack, k, n)
}
