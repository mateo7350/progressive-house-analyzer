// The left column: Rekordbox's own playlist tree (folders and playlists, in its order), then PHA's own groups for
// what is not in Rekordbox yet, and «Nueva playlist» at the foot. Without Rekordbox's tree (it could not be read) the
// playlists PHA knows are listed. PHA's «Loops» folder is one line that opens the loops screen; the mark slides to the
// chosen line.
import type { ReactNode } from 'react'
import * as m from 'motion/react-m'
import { Plus } from 'lucide-react'
import { colors } from '../app/theme'
import type { RailItem, PlaylistSelection } from './libraryPlaylists'
import { PLAYLIST_PREFIX, type TreeItem } from './playlistView'
import { T } from '../texts'

function Row({ label, count, active, depth = 0, onClick, title }: { label: string; count?: number | undefined; active: boolean; depth?: number; onClick?: () => void; title?: string }) {
  return (
    <button type="button" className="pha-rail-item" onClick={onClick} disabled={!onClick} title={title ?? label} aria-pressed={active} style={{ paddingLeft: 12 + depth * 18 }}>
      {active && <m.span layoutId="pha-rail-mark" aria-hidden style={{ position: 'absolute', inset: 0, borderRadius: 8, background: colors.selected, zIndex: 0 }}>
        <span style={{ position: 'absolute', left: 0, top: 8, bottom: 8, width: 3, borderRadius: 2, background: colors.limeEdge }} />
      </m.span>}
      <span style={{ position: 'relative', flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label}</span>
      {count !== undefined && <span style={{ position: 'relative', fontSize: 12, color: colors.textFaint }}>{count}</span>}
    </button>
  )
}

export default function PlaylistTree({ tree, others, total, pending, selected, onSelect, loops, onLoops, onNew, newPanel }: {
  tree: TreeItem[]
  others: RailItem[]
  /** undefined while there is no number yet */
  total: number | undefined
  pending: number
  selected: PlaylistSelection
  onSelect: (id: PlaylistSelection) => void
  /** PHA's «Loops» folder: its id (null until it is first written), the playlists PHA made in it, and whether its screen is open */
  loops: { folderId: string | null; ids: ReadonlySet<string>; open: boolean; count: number }
  onLoops: () => void
  /** null = Rekordbox's playlists could not be read: nothing can be created */
  onNew: (() => void) | null
  newPanel: ReactNode
}) {
  const t = T.library.biblio
  // PHA's own loop playlists stay folded unless the person is looking at them
  const chosen = tree.find(({ node }) => PLAYLIST_PREFIX + node.id === selected)?.node
  const unfolded = loops.open || (chosen !== undefined && loops.ids.has(chosen.id))
  const hasFolder = tree.some(({ node }) => node.id === loops.folderId)
  const loopsRow = (depth: number) => <Row key="loops" label={t.loops} count={loops.count} active={loops.open} depth={depth} onClick={onLoops} />
  return (
    <nav data-playlist-rail aria-label={T.library.playlistTree.playlistsDeRekordbox} className="pha-rail" style={{ flex: 'none', display: 'flex', flexDirection: 'column', gap: 2, alignSelf: 'flex-start', position: 'relative' }}>
      <Row label={t.todos} count={total} active={!loops.open && selected === null} onClick={() => onSelect(null)} />
      {tree.map(({ node, depth }) => {
        const id = PLAYLIST_PREFIX + node.id
        if (node.id === loops.folderId) return loopsRow(depth)
        if (loops.ids.has(node.id) && !unfolded) return null
        if (node.kind === 'folder') return <Row key={node.id} label={node.name} active={false} depth={depth} />
        if (node.kind === 'smart') return <Row key={node.id} label={node.name} active={false} depth={depth} title={T.library.playlistTree.listaInteligenteRekordboxNoGuarda} />
        return <Row key={node.id} label={node.name} count={node.contentIds.length} active={!loops.open && selected === id} depth={depth} onClick={() => onSelect(id)} />
      })}
      {tree.length > 0 && !hasFolder && loopsRow(0)}
      {others.map((i) => (
        <Row key={i.id} label={i.label} count={i.count} active={!loops.open && selected === i.id} onClick={() => onSelect(i.id)} />
      ))}
      {pending > 0 && <Row label={T.library.playlistTree.sinAnalizarTodavia} count={pending} active={!loops.open && selected === 'pending'} onClick={() => onSelect('pending')} />}
      {onNew && (
        <button type="button" className="pha-rail-item" onClick={onNew} style={{ marginTop: 8, color: colors.text, fontWeight: 700 }}>
          <Plus size={16} aria-hidden />{t.nuevaPlaylist}
        </button>
      )}
      {newPanel}
    </nav>
  )
}
