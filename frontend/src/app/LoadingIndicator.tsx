// ONE shared "something is loading" indicator (2026-10-07) - a pulsing dot + a plain-language label saying WHAT
// is loading ("Cargando biblioteca…", "Preparando audio…"), instead of a bespoke spinner/text per call site.
// Used for small, inline/in-place loading (a button's own busy state, a background refresh) - NOT for a big
// list/grid's own loading shape, which stays SkeletonRows/SkeletonCards (LoadingSkeleton.tsx) exactly as before;
// the two are complementary, not a replacement for each other.
import { colors } from './theme'
import { Notice } from './Notice'

export default function LoadingIndicator({ label }: { label: string }) {
  return (
    <span style={{ fontSize: 11.5, color: colors.textFaint, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <span className="pha-pulse" style={{ width: 6, height: 6, borderRadius: '50%', background: colors.limeEdge, flex: 'none' }} />
      {label}
    </span>
  )
}

/** A failed load/action: the reason, in red, never left hanging with no explanation. */
export function LoadingErrorNotice({ message }: { message: string }) {
  return <Notice kind="error" style={{ fontSize: 11.5 }}>{message}</Notice>
}
