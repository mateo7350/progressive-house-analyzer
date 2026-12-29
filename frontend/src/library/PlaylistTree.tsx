// The left column, in two groups. «Vistas de PHA»: every track, the ones in no playlist, the imports PHA has not analyzed
// and «Loops por color», which only PHA fills. «Playlists de Rekordbox»: its own tree (folders and playlists, in its
// order) with «Nueva» beside the title. The three dots of a row are on the row they change: always on a folder and on
// the open playlist, on the others under the pointer or with the keyboard. Without Rekordbox's tree (it could not be
// read) the playlists PHA knows are listed, with no menus. The mark slides to the chosen line.
import { useState, type ComponentType, type ReactNode } from 'react'
import { useTiming } from '../app/useTiming'
import * as m from 'motion/react-m'
import { ChevronRight, CircleDashed, Clock, Ellipsis, Folder, FolderOpen, List, ListMusic, Lock, Plus, Repeat } from '../app/ui/icons'
import { colors } from '../app/theme'
import { Menu, type MenuHeader, type MenuItem } from '../app/ui/Menu'
import { NO_PLAYLIST_GROUP, type RailItem, type PlaylistSelection } from './libraryPlaylists'
import { PLAYLIST_PREFIX, type TreeItem, type TreeNode } from './playlistView'
import { StatusRing } from './StatusMark'
import { T } from '../texts'

/** How far each level of folders steps in, and where the line that joins a folder to what is inside it runs. */
const STEP = 22
const indent = (depth: number): number => 12 + depth * STEP
const Guides = ({ depth }: { depth: number }) => (
  <>{Array.from({ length: depth }, (_, i) => <span key={i} aria-hidden data-folder-line style={{ position: 'absolute', top: 0, bottom: 0, left: indent(i) + 8, width: 1, background: colors.cardBorder }} />)}</>
)

const Mark = () => (
  <m.span layoutId="pha-rail-mark" aria-hidden style={{ position: 'absolute', inset: 0, borderRadius: 8, background: colors.selected }}>
    <span style={{ position: 'absolute', left: 0, top: 8, bottom: 8, width: 3, borderRadius: 2, background: colors.limeEdge }} />
  </m.span>
)

/** One line of the column: what it is, its name, what it counts, and its menu (or what stands in its place). */
function Row({ icon: Icon, label, count, marked, pressed, depth = 0, onClick, title, slot, data }: {
  icon: ComponentType; label: string; count?: ReactNode; marked: boolean; pressed?: boolean; depth?: number
  onClick?: (() => void) | undefined; title?: string | undefined; slot?: ReactNode; data?: Record<string, string>
}) {
  return (
    <div className="pha-rail-row" data-active={marked || undefined} data-disabled={!onClick || undefined} {...data}>
      {marked && <Mark />}
      <Guides depth={depth} />
      <button type="button" className="pha-rail-item" onClick={onClick} disabled={!onClick} title={title ?? label} aria-pressed={pressed ?? marked} style={{ paddingLeft: indent(depth) }}>
        <Icon />
        <span className="pha-rail-name">{label}</span>
        {count !== undefined && <span className="pha-rail-count">{count}</span>}
      </button>
      <span className="pha-rail-slot">{slot}</span>
    </div>
  )
}

export interface RowMenu { header: MenuHeader; label: string; items: MenuItem[] }

/** The three dots of a row, or the turning mark while Rekordbox is being written for it. */
function rowSlot(menu: RowMenu | null, busy: boolean, always: boolean): ReactNode {
  if (busy) return <StatusRing kind="sync" label={T.library.playlists.sincronizando} />
  if (!menu) return null
  return <Menu beside kind="text" className={always ? 'pha-rail-more pha-rail-always' : 'pha-rail-more'} label={menu.label} header={menu.header} trigger={<Ellipsis aria-hidden />} items={menu.items} />
}

export default function PlaylistTree({ tree, others, total, pending, selected, onSelect, loops, onNew, menuOf, busyId, travelled }: {
  tree: TreeItem[]
  others: RailItem[]
  /** undefined while there is no number yet */
  total: number | undefined
  pending: number
  selected: PlaylistSelection
  onSelect: (id: PlaylistSelection) => void
  /** null = Rekordbox's playlists could not be read. `folderId` is PHA's «Loops» (null until it is first written), `ids` the
   *  playlists PHA made in it */
  loops: { folderId: string | null; ids: ReadonlySet<string>; count: number; onOpen: () => void } | null
  /** null = Rekordbox's playlists could not be read: nothing can be created */
  onNew: { folder: () => void; playlist: () => void } | null
  /** what the three dots of a folder or a playlist offer; null = that one has none */
  menuOf: (node: TreeNode) => RowMenu | null
  /** the folder or playlist Rekordbox is being written for right now */
  busyId: string | null
  /** the playlist that was just moved: its trip to the other folder is the slower one */
  travelled: string | null
}) {
  const t = T.library.biblio
  const p = T.library.playlists
  const { base, travel } = useTiming()
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set())
  // the folder just opened: only what was inside it comes in, nothing does when the column first appears
  const [opened, setOpened] = useState<string | null>(null)
  const fold = (id: string) => {
    setOpened(folded.has(id) ? id : null)
    setFolded((now) => { const next = new Set(now); if (!next.delete(id)) next.add(id); return next })
  }

  // PHA's loop playlists are not listed here (they have their own screen); its folder only when something else is in it
  const ownLoops = (node: TreeNode) => !!loops && loops.ids.has(node.id)
  const onlyLoops = !!loops?.folderId && tree.every(({ node }) => node.parentId !== loops.folderId || ownLoops(node))
  const listed = tree.filter(({ node }) => !ownLoops(node) && !(onlyLoops && node.id === loops?.folderId))

  // what is inside a folded folder is not listed; the mark moves to that folder when the open playlist is in there
  let hiddenBelow = Infinity
  const shown = listed.filter(({ node, depth }) => {
    if (depth > hiddenBelow) return false
    hiddenBelow = node.kind === 'folder' && folded.has(node.id) ? depth : Infinity
    return true
  })
  const parents = new Map(tree.map(({ node }) => [node.id, node.parentId]))
  // rows are measured (to slide them) only when which ones are listed, or their order, changes: not on every render
  const arrangement = shown.map(({ node }) => node.id).join()
  const visible = new Set(shown.map(({ node }) => node.id))
  const chosenId = selected?.startsWith(PLAYLIST_PREFIX) ? selected.slice(PLAYLIST_PREFIX.length) : null
  let markedFolder: string | null = null
  for (let id = chosenId, guard = 0; id !== null && guard < 20 && !visible.has(id); guard++) {
    const parent: string | null = parents.get(id) ?? null
    if (parent !== null && visible.has(parent)) markedFolder = parent
    id = parent
  }
  const playlistsIn = (folderId: string): number => listed.filter(({ node }) => {
    if (node.kind === 'folder') return false
    for (let id = node.parentId, guard = 0; id !== null && guard < 20; id = parents.get(id) ?? null, guard++) if (id === folderId) return true
    return false
  }).length

  const phaGroups = others.filter((i) => !i.id.startsWith(PLAYLIST_PREFIX))
  const unread = others.filter((i) => i.id.startsWith(PLAYLIST_PREFIX))
  const group = (i: RailItem) => <Row key={i.id} icon={i.id === NO_PLAYLIST_GROUP ? CircleDashed : ListMusic} label={i.label} count={i.count} marked={selected === i.id} onClick={() => onSelect(i.id)} />

  return (
    <nav data-playlist-rail aria-label={T.library.playlistTree.playlistsDeRekordbox} className="pha-rail">
      <div className="pha-rail-title">{t.vistas}</div>
      <Row icon={List} label={t.todos} count={total} marked={selected === null} onClick={() => onSelect(null)} />
      {phaGroups.map(group)}
      {pending > 0 && <Row icon={Clock} label={T.library.playlistTree.sinAnalizarTodavia} count={pending} marked={selected === 'pending'} onClick={() => onSelect('pending')} />}
      {loops && (
        <Row icon={Repeat} label={t.loops} marked={false} onClick={loops.onOpen} data={{ 'data-loops': '' }}
          count={<>{loops.count}<span className="pha-rail-wide"> {t.playlistsPalabra(loops.count)}</span></>}
          slot={<span title={t.soloPha} style={{ display: 'flex', color: colors.textFaint }}><Lock aria-label={t.soloPha} role="img" /></span>} />
      )}

      <div className="pha-rail-title" style={{ marginTop: 16 }}>
        <span style={{ flex: 1 }}>{T.library.playlistTree.playlistsDeRekordbox}</span>
        {onNew && (
          <Menu beside kind="text" className="pha-rail-new" data-new label={p.nueva} trigger={<><Plus aria-hidden />{p.nueva}</>}
            items={[
              { id: 'playlist', label: p.menuPlaylist, icon: ListMusic, onSelect: onNew.playlist },
              { id: 'carpeta', label: p.menuCarpeta, icon: Folder, onSelect: onNew.folder },
            ]} />
        )}
      </div>
      {shown.map(({ node, depth }) => {
        // a row slides to its new place when what is above it opens, closes or changes
        const row = (content: ReactNode) => (
          <m.div key={node.id} layout="position" layoutDependency={arrangement} initial={opened !== null && node.parentId === opened ? { opacity: 0 } : false} animate={{ opacity: 1 }}
            transition={{ opacity: base, layout: travelled === node.id ? travel : base }}>
            {content}
          </m.div>
        )
        const id = PLAYLIST_PREFIX + node.id
        const busy = busyId === node.id
        if (node.kind === 'folder') {
          const open = !folded.has(node.id)
          const marked = markedFolder === node.id
          const Icon = open ? FolderOpen : Folder
          return row(
            <div className="pha-rail-row" data-folder={node.name} data-active={marked || undefined}>
              {marked && <Mark />}
              <Guides depth={depth} />
              <button type="button" className="pha-rail-item pha-rail-folder" onClick={() => fold(node.id)} aria-expanded={open} title={p.plegar(node.name)} style={{ paddingLeft: indent(depth) }}>
                <Icon aria-hidden />
                <span className="pha-rail-name">{node.name}</span>
                {!open && <span className="pha-rail-count">{p.cuantas(playlistsIn(node.id))}</span>}
                <span className="pha-rail-chevron" data-open={open || undefined}><ChevronRight aria-hidden /></span>
              </button>
              <span className="pha-rail-slot">{rowSlot(menuOf(node), busy, true)}</span>
            </div>,
          )
        }
        const chosen = selected === id
        const smart = node.kind === 'smart'
        return row(
          <Row icon={ListMusic} label={node.name} depth={depth} marked={chosen}
            count={smart ? undefined : node.contentIds.length}
            title={smart ? T.library.playlistTree.listaInteligenteRekordboxNoGuarda : undefined}
            onClick={smart ? undefined : () => onSelect(id)}
            data={{ 'data-playlist-row': node.name }}
            slot={rowSlot(menuOf(node), busy, chosen)} />,
        )
      })}
      {unread.map(group)}
    </nav>
  )
}
