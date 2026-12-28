// Fixed bar at the very top of the app, mounted once in AppShell.tsx (never unmounts): a Discover import that failed
// after the user left that screen. One row per notice; each stays until it is closed.
import { useSyncExternalStore } from 'react'
import { X, AlertTriangle } from 'lucide-react'
import { colors, transitionOf } from './theme'
import { subscribe, getNotices, dismissNotice } from './importNoticesStore'
import { T } from '../texts'

export default function ImportNoticesBar({ sidebarWidth }: { sidebarWidth: number }) {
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
        background: colors.bg,
        transition: transitionOf('left'),
      }}
    >
      {notices.map((n) => (
          <div
            key={n.id}
            style={{
              padding: '10px 16px',
              display: 'flex',
              alignItems: 'center',
              gap: 12,
              borderLeft: `3px solid ${colors.text}`,
              background: colors.selected,
            }}
          >
            <AlertTriangle size={15} color={colors.text} style={{ flex: 'none' }} />
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontSize: 13, fontWeight: 700, color: colors.text, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {T.app.importNoticesBar.noSePudoImportar}: {n.artist} – {n.title}
              </div>
              <div style={{ fontSize: 12, color: colors.textDim, marginTop: 2 }}>{n.message}</div>
            </div>
            <button
              onClick={() => dismissNotice(n.id)}
              title={T.app.importNoticesBar.cerrar}
              style={{ background: 'transparent', border: 'none', color: colors.textFaint, cursor: 'pointer', padding: 4, display: 'flex', flex: 'none' }}
            >
              <X size={14} />
            </button>
          </div>
      ))}
    </div>
  )
}
