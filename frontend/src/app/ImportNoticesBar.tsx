// Fixed bar at the very top of the app, mounted once in AppShell.tsx (never unmounts), so a Discover import's
// result stays visible across section switches - same pattern as AnalysisRunsBar.tsx (bottom, for ANALYZE runs).
// One row per notice (2026-10-07, req. 4: "los avisos no se pisan") - a second import while the first notice is
// still showing stacks below it instead of replacing it.
import { useSyncExternalStore } from 'react'
import { Check, X, AlertTriangle } from 'lucide-react'
import { colors, buttonPrimary, motion } from './theme'
import { subscribe, getNotices, dismissNotice } from './importNoticesStore'
import { T } from '../texts'

export default function ImportNoticesBar({ sidebarWidth, onViewLibrary }: { sidebarWidth: number; onViewLibrary: () => void }) {
  const notices = useSyncExternalStore(subscribe, getNotices)
  if (notices.length === 0) return null

  return (
    <div
      className="pha-enter"
      style={{
        position: 'fixed',
        left: sidebarWidth,
        right: 0,
        top: 0,
        zIndex: 950,
        display: 'flex',
        flexDirection: 'column',
        gap: 1,
        maxHeight: '60vh',
        overflowY: 'auto',
        borderBottom: `1px solid ${colors.cardBorder}`,
        background: colors.sidebar,
        transition: T.app.importNoticesBar.left(motion.base, motion.ease),
      }}
    >
      {notices.map((n) => {
        const isError = n.kind === 'error'
        return (
          <div
            key={n.id}
            style={{
              padding: '10px 16px',
              display: 'flex',
              alignItems: 'center',
              gap: 12,
              borderLeft: `3px solid ${isError ? colors.danger : colors.good}`,
              background: isError ? colors.dangerWash : colors.goodWash,
            }}
          >
            {isError ? <AlertTriangle size={15} color={colors.danger} style={{ flex: 'none' }} /> : <Check size={15} color={colors.good} style={{ flex: 'none' }} />}
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontSize: 13, fontWeight: 700, color: colors.text, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {isError ? T.app.importNoticesBar.noSePudoImportar : T.app.importNoticesBar.importado}: {n.artist} – {n.title}
              </div>
              {isError && n.message && <div style={{ fontSize: 12, color: colors.textDim, marginTop: 2 }}>{n.message}</div>}
            </div>
            {!isError && (
              <button onClick={onViewLibrary} style={{ ...buttonPrimary, flex: 'none', padding: '6px 12px', fontSize: 12 }}>
                {T.app.importNoticesBar.verEnBiblioteca}
              </button>
            )}
            <button
              onClick={() => dismissNotice(n.id)}
              title={T.app.importNoticesBar.cerrar}
              style={{ background: 'transparent', border: 'none', color: colors.textFaint, cursor: 'pointer', padding: 4, display: 'flex', flex: 'none' }}
            >
              <X size={14} />
            </button>
          </div>
        )
      })}
    </div>
  )
}
