// Shared playlist grouping/filtering for "Para revisar" and "Vocales": both group their items by the same
// read-only playlist data (scripts/rekordbox_writers/playlists_readonly.py -> PlaylistGroup in reviewLogic.ts).
// A track can be in several groups; the active download playlist (or the matching Rekordbox playlist) is listed
// first by the backend already. The chosen tab persists per browser (localStorage; never sent anywhere).
import type { PlaylistGroup } from './reviewLogic'

const STORAGE_KEY = 'pha.prepare.playlistFilter'
export const ALL_GROUP = '__all__'

export function loadPersistedPlaylistFilter(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

export function savePersistedPlaylistFilter(id: string | null): void {
  try {
    if (id) localStorage.setItem(STORAGE_KEY, id)
    else localStorage.removeItem(STORAGE_KEY)
  } catch {
    // per-browser convenience only; nothing breaks if storage is unavailable
  }
}

/** Persisted tab if it still exists, else the active download playlist, else "Todos". */
export function resolveInitialGroup(groups: PlaylistGroup[], persisted: string | null): string {
  if (persisted === ALL_GROUP || (persisted && groups.some((g) => g.id === persisted))) return persisted as string
  return groups.find((g) => g.active)?.id ?? ALL_GROUP
}

export function filterByGroup<T extends { groups?: string[] }>(items: T[], groupId: string): T[] {
  if (groupId === ALL_GROUP) return items
  return items.filter((i) => (i.groups ?? ['none']).includes(groupId))
}

export function groupLabel(group: PlaylistGroup): string {
  return group.kind === 'none' ? group.name : group.label
}
