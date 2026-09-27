// Small shared status pill used by Library/Prepare to render
// WorkflowStatus/ArtifactStatus consistently. Not used by the Trainer.
import { colors, pillStyle } from './theme'
import type { WorkflowStatus } from './types/track'

const WORKFLOW_LABEL: Record<WorkflowStatus, string> = {
  discovered: 'Discovered',
  classified: 'Classified',
  downloaded: 'Downloaded',
  imported: 'Imported',
  analyzing: 'Analyzing',
  analyzed: 'Analyzed',
  cues_ready: 'Cues ready',
  cues_approved: 'Cues approved',
  rekordbox_synced: 'Synced',
  error: 'Error',
}

// Design status pills: tinted wash + matching text (green = done, amber =
// in progress / needs attention, neutral = not started, red = error).
const NEUTRAL = { wash: colors.neutralWash, text: colors.textDim }
const PROGRESS = { wash: colors.warnWash, text: colors.warn }
const DONE = { wash: colors.goodWash, text: colors.good }
const WORKFLOW_TONE: Record<WorkflowStatus, { wash: string; text: string }> = {
  discovered: NEUTRAL,
  classified: NEUTRAL,
  downloaded: NEUTRAL,
  imported: NEUTRAL,
  analyzing: PROGRESS,
  analyzed: DONE,
  cues_ready: PROGRESS,
  cues_approved: DONE,
  rekordbox_synced: DONE,
  error: { wash: colors.dangerWash, text: colors.danger },
}

export function WorkflowStatusPill({ status }: { status: WorkflowStatus }) {
  const tone = WORKFLOW_TONE[status]
  return <span style={pillStyle(tone.wash, tone.text)}>{WORKFLOW_LABEL[status]}</span>
}

export function RatingStars({ rating }: { rating?: number }) {
  if (!rating) return <span style={{ color: colors.textFaint, fontSize: 12 }}>—</span>
  return (
    <span style={{ color: colors.warn, fontSize: 13, letterSpacing: 1 }}>
      {'★'.repeat(rating)}
      <span style={{ color: colors.inputBorder }}>{'★'.repeat(5 - rating)}</span>
    </span>
  )
}

export function ColorSwatch({ color }: { color?: string | null }) {
  if (!color) return <span style={{ color: colors.textFaint, fontSize: 12 }}>—</span>
  const hex: Record<string, string> = {
    pink: '#ff5cb3',
    red: '#ff5c5c',
    orange: '#ff8c1a',
    yellow: '#ffd166',
    green: '#4ee08a',
    aqua: '#3fd4d4',
    blue: '#3b7fd9',
    purple: '#b06cf2',
  }
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <span style={{ width: 10, height: 10, borderRadius: '50%', background: hex[color] ?? '#666', display: 'inline-block' }} />
      <span style={{ fontSize: 11, color: colors.textDim, textTransform: 'capitalize' }}>{color}</span>
    </span>
  )
}
