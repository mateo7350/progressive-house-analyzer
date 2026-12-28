// One section of Ajustes: all the same width, a title, what it is for and, on the right, its action.
import type { HTMLAttributes, ReactNode } from 'react'
import { cardStyle, colors } from '../app/theme'

export default function SettingsCard({ title, hint, action, children, ...rest }: { title: string; hint?: string; action?: ReactNode; children?: ReactNode } & Omit<HTMLAttributes<HTMLElement>, 'title'>) {
  return (
    <section {...rest} style={{ ...cardStyle, maxWidth: 680, borderRadius: 12, padding: 18, marginBottom: 14 }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16 }}>
        <div style={{ minWidth: 0 }}>
          <h2 style={{ fontSize: 14, fontWeight: 700, margin: 0 }}>{title}</h2>
          {hint && <div style={{ fontSize: 12.5, color: colors.textDim, marginTop: 4, lineHeight: 1.5 }}>{hint}</div>}
        </div>
        {action}
      </div>
      {children}
    </section>
  )
}
