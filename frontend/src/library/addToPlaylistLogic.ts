// «Agregar a una playlist»: which playlists can receive tracks and which tracks can still be picked for one. Nothing here
// writes anything; the write is one call (reviewApi.playlistAdd) after a confirmation.
import { flattenTree } from './playlistView'

interface Node { id: string; name: string; kind: string; parentId: string | null; contentIds: string[] }
export interface PlaylistTarget { id: string; label: string; contentIds: string[] }

const SEPARATOR = ' › '

/** Every normal playlist (not a folder, not a smart list: nothing can be added to those), labelled with its folders, in Rekordbox's
 *  order. `skip` leaves out the ones only PHA fills («Loops»). */
export function playlistTargets(tree: Node[], skip: ReadonlySet<string> = new Set()): PlaylistTarget[] {
  const byId = new Map(tree.map((n) => [n.id, n]))
  const labelOf = (n: Node): string => {
    const names = [n.name]
    for (let p = n.parentId ? byId.get(n.parentId) : undefined, guard = 0; p && guard < 20; p = p.parentId ? byId.get(p.parentId) : undefined, guard++) names.unshift(p.name)
    return names.join(SEPARATOR)
  }
  return flattenTree(tree as never).map((i) => i.node as unknown as Node).filter((n) => n.kind === 'playlist' && !skip.has(n.id)).map((n) => ({ id: n.id, label: labelOf(n), contentIds: n.contentIds }))
}

/** The picked tracks that can really be added: the ones the playlist already has are left out (never a second copy). */
export function addable(picked: string[], target: PlaylistTarget | undefined): string[] {
  const has = new Set(target?.contentIds ?? [])
  return picked.filter((id) => !has.has(id))
}
