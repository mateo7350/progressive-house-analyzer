// The state of what PHA keeps in Rekordbox, the same way everywhere: a round icon, a word, and why.
import type { ReactNode } from 'react'
import { Check, CircleAlert, Pause, RefreshCw } from 'lucide-react'
import { colors } from '../app/theme'
import type { StatusKind } from './playlistStatus'

const LOOK: Record<StatusKind, { color: string; icon: typeof Check }> = {
  ok: { color: colors.statusOk, icon: Check },
  sync: { color: colors.limeEdge, icon: RefreshCw },
  pending: { color: colors.statusWait, icon: Pause },
  error: { color: colors.statusError, icon: CircleAlert },
}

export default function StatusMark({ kind, word, children }: { kind: StatusKind; word: string; children?: ReactNode }) {
  const { color, icon: Icon } = LOOK[kind]
  return (
    <>
      <span aria-hidden className={kind === 'sync' ? 'pha-pulse' : undefined} style={{ flex: 'none', display: 'inline-grid', placeContent: 'center', width: 18, height: 18, borderRadius: '50%', border: `1.5px solid ${color}`, color }}>
        <Icon size={11} />
      </span>
      <b>{word}</b>
      {children && <span style={{ color: colors.textDim, minWidth: 0 }}>{children}</span>}
    </>
  )
}
