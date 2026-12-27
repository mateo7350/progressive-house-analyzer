// Discover's card-shaped placeholders (motion.css's `.pha-skeleton`).
import type { CSSProperties } from 'react'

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
