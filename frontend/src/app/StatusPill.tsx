// Small shared status pill used by Library/Prepare to render
// WorkflowStatus/ArtifactStatus consistently. Not used by the Trainer.
import { colors } from './theme'
import type { WorkflowStatus } from './types/track'

const WORKFLOW_LABEL: Record<WorkflowStatus, string> = {
  discovered: 'DISCOVERED',
  classified: 'CLASSIFIED',
  downloaded: 'DOWNLOADED',
  imported: 'IMPORTED',
  analyzing: 'ANALYZING',
  analyzed: 'ANALYZED',
  cues_ready: 'CUES READY',
  cues_approved: 'CUES APPROVED',
  rekordbox_synced: 'SYNCED',
  error: 'ERROR',
}

const WORKFLOW_COLOR: Record<WorkflowStatus, string> = {
  discovered: colors.textFaint,
  classified: colors.textDim,
  downloaded: colors.textDim,
  imported: colors.textDim,
  analyzing: colors.warn,
  analyzed: '#8bd450',
  cues_ready: colors.warn,
  cues_approved: '#8bd450',
  rekordbox_synced: colors.good,
  error: colors.danger,
}

export function WorkflowStatusPill({ status }: { status: WorkflowStatus }) {
  const c = WORKFLOW_COLOR[status]
  return (
    <span
      style={{
        display: 'inline-block',
        fontSize: 10,
        fontWeight: 700,
        letterSpacing: 0.5,
        color: c,
        border: `1px solid ${c}`,
        borderRadius: 3,
        padding: '2px 6px',
        whiteSpace: 'nowrap',
      }}
    >
      {WORKFLOW_LABEL[status]}
    </span>
  )
}

export function RatingStars({ rating }: { rating?: number }) {
  if (!rating) return <span style={{ color: colors.textFaint, fontSize: 12 }}>—</span>
  return (
    <span style={{ color: '#ff8c1a', fontSize: 13, letterSpacing: 1 }}>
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
