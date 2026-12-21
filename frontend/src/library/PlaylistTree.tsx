// The left column: Rekordbox's own playlist tree (folders and playlists, in its order), then PHA's own groups for
// what is not in Rekordbox yet. Without Rekordbox's tree (it could not be read) the playlists PHA knows are listed.
import { colors, FONT_UI } from '../app/theme'
import type { RailItem, PlaylistSelection } from './libraryPlaylists'
import { PLAYLIST_PREFIX, type TreeItem } from './playlistView'
import { T } from '../texts'

function Row({ label, count, active, depth = 0, onClick, title }: { label: string; count?: number; active: boolean; depth?: number; onClick?: () => void; title?: string }) {
  return (
    <button
      onClick={onClick}
      disabled={!onClick}
      title={title ?? label}
      aria-pressed={active}
      style={{
        display: 'flex', alignItems: 'center', gap: 8, width: '100%', padding: `6px 12px 6px ${12 + depth * 14}px`, border: 'none',
        cursor: onClick ? 'pointer' : 'default', textAlign: 'left', fontFamily: FONT_UI, fontSize: 12.5, fontWeight: active ? 700 : 500,
        color: active ? colors.text : onClick ? colors.textDim : colors.textFaint, background: active ? colors.accentWash : 'transparent',
        borderLeft: `2px solid ${active ? colors.accent : 'transparent'}`,
      }}
    >
      <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label}</span>
      {count !== undefined && <span style={{ fontSize: 11, color: colors.textFaint, fontVariantNumeric: 'tabular-nums' }}>{count}</span>}
    </button>
  )
}

export default function PlaylistTree({ tree, others, total, pending, selected, onSelect }: {
  tree: TreeItem[]
  others: RailItem[]
  total: number
  pending: number
  selected: PlaylistSelection
  onSelect: (id: PlaylistSelection) => void
}) {
  return (
    <nav data-playlist-rail aria-label={T.library.playlistTree.playlistsDeRekordbox} style={{ width: 210, flex: 'none', border: `1px solid ${colors.cardBorder}`, borderRadius: 12, background: colors.bg, padding: '8px 0', alignSelf: 'flex-start' }}>
      <Row label={T.library.playlistTree.todosLosTemas} count={total} active={selected === null} onClick={() => onSelect(null)} />
      {tree.length > 0 && <div style={{ height: 1, background: colors.divider, margin: '6px 0' }} />}
      {tree.map(({ node, depth }) => {
        const id = PLAYLIST_PREFIX + node.id
        if (node.kind === 'folder') return <Row key={node.id} label={`▾ ${node.name}`} active={false} depth={depth} />
        if (node.kind === 'smart') return <Row key={node.id} label={node.name} active={false} depth={depth} title={T.library.playlistTree.listaInteligenteRekordboxNoGuarda} />
        return <Row key={node.id} label={node.name} count={node.contentIds.length} active={selected === id} depth={depth} onClick={() => onSelect(id)} />
      })}
      {others.length > 0 && <div style={{ height: 1, background: colors.divider, margin: '6px 0' }} />}
      {others.map((i) => (
        <Row key={i.id} label={i.label} count={i.count} active={selected === i.id} onClick={() => onSelect(i.id)} />
      ))}
      {pending > 0 && <Row label={T.library.playlistTree.sinAnalizarTodavia} count={pending} active={selected === 'pending'} onClick={() => onSelect('pending')} />}
    </nav>
  )
}
