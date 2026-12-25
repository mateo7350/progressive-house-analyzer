// How far the write that is running has got, told by the writer itself: review_api.py prints one line per real step on
// stderr ("PHA_PROGRESS {...}"). The write screen reads it while it waits; nothing here is ever worked out from a timer.

export interface WriteProgress {
  /** goes up with every real write, so the last one's steps are never taken for this one's */
  run: number
  /** null before the writer says anything */
  phase: 'copy' | 'write' | 'review' | null
  /** content ids read back from Rekordbox after the write, in the order they were */
  verified: string[]
}

const PREFIX = 'PHA_PROGRESS '

export function createWriteProgress() {
  let state: WriteProgress = { run: 0, phase: null, verified: [] }
  let rest = ''
  return {
    reset() {
      state = { run: state.run + 1, phase: null, verified: [] }
      rest = ''
    },
    /** A piece of the writer's stderr, cut anywhere. */
    feed(chunk: string) {
      const lines = (rest + chunk).split('\n')
      rest = lines.pop() ?? ''
      for (const line of lines) {
        if (!line.startsWith(PREFIX)) continue
        let step: { phase?: unknown; contentId?: unknown }
        try {
          step = JSON.parse(line.slice(PREFIX.length)) as { phase?: unknown; contentId?: unknown }
        } catch {
          continue
        }
        if (step.phase === 'verified' && typeof step.contentId === 'string') state = { ...state, verified: [...state.verified, step.contentId] }
        else if (step.phase === 'copy' || step.phase === 'write' || step.phase === 'review') state = { ...state, phase: step.phase }
      }
    },
    read: (): WriteProgress => state,
  }
}
