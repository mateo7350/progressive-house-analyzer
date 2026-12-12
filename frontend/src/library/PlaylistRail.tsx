import { colors, FONT_UI } from '../app/theme'
import type { PlaylistSelection, RailItem } from './libraryPlaylists'

function RailButton({ label, count, active, onClick }: { label: string; count: number; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      aria-pressed={active}
      style={{
        display: 'flex', alignItems: 'center', gap: 8, width: '100%', padding: '7px 12px', border: 'none', cursor: 'pointer', textAlign: 'left',
        fontFamily: FONT_UI, fontSize: 12.5, fontWeight: active ? 700 : 500, color: active ? colors.text : colors.textDim,
        background: active ? colors.accentWash : 'transparent', borderLeft: `2px solid ${active ? colors.accent : 'transparent'}`,
      }}
    >
      <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label}</span>
      <span style={{ fontSize: 11, color: colors.textFaint, fontVariantNumeric: 'tabular-nums' }}>{count}</span>
    </button>
  )
}

export default function PlaylistRail({ items, total, pending, selected, onSelect }: {
  items: RailItem[]
  total: number
  pending: number
  selected: PlaylistSelection
  onSelect: (id: PlaylistSelection) => void
}) {
  const folders = [...new Set(items.map((i) => i.folder))]
  return (
    <nav data-playlist-rail aria-label="Playlists de Rekordbox" style={{ width: 200, flex: 'none', border: `1px solid ${colors.cardBorder}`, borderRadius: 12, background: colors.bg, padding: '8px 0', alignSelf: 'flex-start' }}>
      <RailButton label="Todos los temas" count={total} active={selected === null} onClick={() => onSelect(null)} />
      {folders.map((folder) => (
        <div key={folder || 'raíz'}>
          <div style={{ padding: '10px 14px 4px', fontSize: 10.5, fontWeight: 700, letterSpacing: '0.04em', color: colors.textFaint }}>{folder || 'Playlists'}</div>
          {items.filter((i) => i.folder === folder).map((i) => (
            <RailButton key={i.id} label={i.label} count={i.count} active={selected === i.id} onClick={() => onSelect(i.id)} />
          ))}
        </div>
      ))}
      {pending > 0 && <RailButton label="Sin analizar todavía" count={pending} active={selected === 'pending'} onClick={() => onSelect('pending')} />}
    </nav>
  )
}
