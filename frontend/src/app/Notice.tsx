// A warning, an error or a confirmation: an icon and words, with no colour of their own.
import type { CSSProperties, HTMLAttributes, ReactNode } from 'react'
import { Check, CircleAlert, TriangleAlert } from 'lucide-react'
import { colors } from './theme'

const ICON = { error: CircleAlert, warn: TriangleAlert, ok: Check } as const

export function Notice({ kind, children, style, ...rest }: { kind: keyof typeof ICON; children: ReactNode; style?: CSSProperties } & Omit<HTMLAttributes<HTMLDivElement>, 'style'>) {
  const Icon = ICON[kind]
  return (
    <div {...rest} style={{ display: 'flex', gap: 6, alignItems: 'flex-start', color: colors.text, ...style }}>
      <Icon size="1.15em" aria-hidden style={{ flex: 'none', marginTop: '0.15em' }} />
      <span style={{ minWidth: 0 }}>{children}</span>
    </div>
  )
}
