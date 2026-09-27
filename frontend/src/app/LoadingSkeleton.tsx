// Shared shimmer placeholder (motion.css's `.pha-skeleton`) for the "Cargando…"/"Loading…" plain-text states
// scattered across the app - one component instead of a bespoke treatment per file.
import type { CSSProperties } from 'react'

/** `rows` skeleton bars, each `height` tall (px). Used for list/table loading states (Library, Review). */
export function SkeletonRows({ rows = 4, height = 40, gap = 1 }: { rows?: number; height?: number; gap?: number }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap }}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="pha-skeleton" style={{ height, opacity: 1 - i * 0.12 }} />
      ))}
    </div>
  )
}

/** `count` card-shaped skeleton blocks in a grid, matching Discover's result-card layout. */
export function SkeletonCards({ count = 6 }: { count?: number }) {
  const cardStyle: CSSProperties = { height: 220, borderRadius: 10 }
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: 16 }}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="pha-skeleton" style={cardStyle} />
      ))}
    </div>
  )
}

/** A single inline shimmer line, for the smaller dialog-loading spots that used to just say "Cargando…". */
export function SkeletonLine({ width = 160, height = 12 }: { width?: number | string; height?: number }) {
  return <div className="pha-skeleton" style={{ width, height, display: 'inline-block' }} />
}
