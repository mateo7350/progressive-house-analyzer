// Shared section header (title + one-line subtitle) used by Library,
// Discover, Prepare, and Settings so all four read as one consistent app
// chrome. Mix Trainer keeps its own internal header untouched.
import { colors } from './theme'

export default function SectionHeader({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div style={{ marginBottom: 28 }}>
      <div style={{ fontSize: 19, fontWeight: 700, letterSpacing: 0.4 }}>{title}</div>
      <div style={{ fontSize: 12.5, color: colors.textDim, marginTop: 4 }}>{subtitle}</div>
    </div>
  )
}
