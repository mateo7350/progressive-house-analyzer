// The state of what PHA keeps in Rekordbox, the same way everywhere: a round mark, a word, and why.
// Ring and symbol are one drawing with one centre (boceto N28), so the symbol can not fall half a pixel off.
import type { ReactNode } from 'react'
import { colors } from '../app/theme'
import type { StatusKind } from './playlistStatus'

const LOOK: Record<StatusKind, { color: string; width: number; paths: string[] }> = {
  ok: { color: colors.statusOk, width: 1.6, paths: ['M6.4 10.3l2.4 2.4 4.8-5.2'] },
  sync: {
    color: colors.limeEdge, width: 1.6,
    paths: ['M5.87 8.81A4.3 4.3 0 0 1 13.56 7.6', 'M11.28 6.58L13.56 7.6L14.58 5.32', 'M14.13 11.19A4.3 4.3 0 0 1 6.44 12.4', 'M8.72 13.42L6.44 12.4L5.42 14.68'],
  },
  pending: { color: colors.statusWait, width: 1.75, paths: ['M8.2 7.2v5.6M11.8 7.2v5.6'] },
  error: { color: colors.statusError, width: 1.75, paths: ['M10 6.375v4.125M10 13.62v.01'] },
}

/** The mark alone, for where there is no room for the word (a row of the column while Rekordbox is being written). It turns
 *  only when it says «sincronizando», which is only while something is really being written. */
export function StatusRing({ kind, label }: { kind: StatusKind; label?: string | undefined }) {
  const { color, width, paths } = LOOK[kind]
  return (
    <svg data-status-mark={kind} viewBox="0 0 20 20" width="20" height="20" fill="none" stroke={color} strokeLinecap="round" strokeLinejoin="round"
      role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : true}
      className={kind === 'sync' ? 'pha-spin' : undefined} style={{ flex: 'none' }}>
      <circle cx="10" cy="10" r="9.1" strokeWidth="1.5" />
      {paths.map((d) => <path key={d} d={d} strokeWidth={width} />)}
    </svg>
  )
}

export default function StatusMark({ kind, word, children }: { kind: StatusKind; word: string; children?: ReactNode }) {
  return (
    <>
      <StatusRing kind={kind} />
      <b>{word}</b>
      {children && <span style={{ color: colors.textDim, minWidth: 0 }}>{children}</span>}
    </>
  )
}
