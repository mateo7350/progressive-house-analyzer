// «Nueva playlist»: what can be typed, which folders can hold it, which tracks can be picked, and when the button may be
// pressed. Nothing here writes anything; the write is one call (reviewApi.playlistCreate) after a confirmation.
import { flattenTree } from './playlistView'

const MAX_NAME_LENGTH = 120

interface Node { id: string; name: string; kind: string; parentId: string | null }
export interface FolderOption { id: string | null; label: string; depth: number }

/** «Al principio (sin carpeta)» first, then every folder with its depth, in Rekordbox's own order. */
export function folderOptions(tree: Node[], rootLabel: string): FolderOption[] {
  const folders = flattenTree(tree.map((n) => ({ ...n, contentIds: [] as string[] })) as never).filter((i) => i.node.kind === 'folder')
  return [{ id: null, label: rootLabel, depth: 0 }, ...folders.map((f) => ({ id: f.node.id, label: f.node.name, depth: f.depth + 1 }))]
}

export type NameProblem = 'empty' | 'invalid' | 'repeated' | null

/** Same rule the server applies (playlist_edit_v1.check_new_playlist), so a refusal is seen before pressing anything. */
export function nameProblem(name: string, parentId: string | null, tree: Node[]): NameProblem {
  const clean = name.trim()
  if (!clean) return 'empty'
  if (clean.includes('>') || clean.length > MAX_NAME_LENGTH) return 'invalid'
  return tree.some((n) => n.parentId === parentId && n.name.trim() === clean) ? 'repeated' : null
}

/** A track is ticked or un-ticked; the playlist is made in the order they were ticked. */
export function toggleTrack(picked: string[], id: string): string[] {
  return picked.includes(id) ? picked.filter((p) => p !== id) : [...picked, id]
}

export interface PickableTrack { id: string; title: string; artist: string }

/** The collection filtered by what was typed (title or artist), by artist and title. */
export function pickable(tracks: Record<string, { title: string; artist: string }>, query: string): PickableTrack[] {
  const q = query.trim().toLowerCase()
  return Object.entries(tracks)
    .map(([id, t]) => ({ id, title: t.title, artist: t.artist }))
    .filter((t) => !q || `${t.artist} ${t.title}`.toLowerCase().includes(q))
    .sort((a, b) => a.artist.localeCompare(b.artist) || a.title.localeCompare(b.title))
}
