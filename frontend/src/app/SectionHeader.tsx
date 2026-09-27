// Shared section header (title + one-line subtitle) used by Library,
// Discover, Prepare, and Settings so all four read as one consistent app
// chrome. Mix Trainer keeps its own internal header.
import type { ReactNode } from 'react'
import { colors } from './theme'

export default function SectionHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: ReactNode }) {
  return (
    <div style={{ marginBottom: 20, display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
      <div>
        <h1 style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-0.01em', margin: 0 }}>{title}</h1>
        {subtitle && <div style={{ fontSize: 13, color: colors.textFaint, marginTop: 6 }}>{subtitle}</div>}
      </div>
      {right}
    </div>
  )
}
