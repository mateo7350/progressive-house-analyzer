// User-defined libraries (Library view): create/rename/delete a custom-named library, and move tracks (one or many
// at once) into one or back to unassigned. Shared state - AppShell.tsx creates ONE instance, same pattern as
// useReviewState/useVocalState, so it isn't refetched every time Library is opened. Entirely independent of the
// old/new/dev `source` tag (a technical pipeline-provenance marker elsewhere) - see track_libraries.py.
import { useCallback, useEffect, useState } from 'react'
import { reviewApi } from '../prepare/reviewApi'
import type { TrackLibrary } from '../prepare/reviewLogic'

export function useLibraryState() {
  const [libraries, setLibraries] = useState<TrackLibrary[]>([])
  const [assignments, setAssignments] = useState<Record<string, string>>({})
  // 2026-10-07: same reasoning as useReviewState's own `loading` - starts true, never false, so there is no render
  // where libraries=[] reads as "confirmed no libraries yet" before the real fetch has even started.
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    const res = await reviewApi.libraryList()
    if (res.ok) {
      setLibraries(res.data.libraries)
      setAssignments(res.data.assignments)
    } else setError(res.message)
    setLoading(false)
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const create = useCallback(async (name: string): Promise<TrackLibrary | null> => {
    setError(null)
    const res = await reviewApi.libraryCreate(name)
    if (!res.ok) {
      setError(res.message)
      return null
    }
    setLibraries((ls) => [...ls, res.data.library])
    return res.data.library
  }, [])

  const rename = useCallback(async (id: string, name: string): Promise<boolean> => {
    setError(null)
    const res = await reviewApi.libraryRename(id, name)
    if (!res.ok) {
      setError(res.message)
      return false
    }
    setLibraries((ls) => ls.map((l) => (l.id === id ? res.data.library : l)))
    return true
  }, [])

  const remove = useCallback(async (id: string): Promise<boolean> => {
    setError(null)
    const res = await reviewApi.libraryDelete(id)
    if (!res.ok) {
      setError(res.message)
      return false
    }
    setLibraries((ls) => ls.filter((l) => l.id !== id))
    setAssignments((a) => {
      const next: Record<string, string> = {}
      for (const [key, libId] of Object.entries(a)) if (libId !== id) next[key] = libId
      return next
    })
    return true
  }, [])

  /** `libraryId: null` unassigns every given key. A single key and a bulk move (multi-select in Library) are the
   * exact same call - see track_libraries.assign(). */
  const assign = useCallback(async (keys: string[], libraryId: string | null): Promise<boolean> => {
    setError(null)
    const res = await reviewApi.libraryAssign(keys, libraryId)
    if (!res.ok) {
      setError(res.message)
      return false
    }
    setAssignments((a) => {
      const next = { ...a }
      for (const key of keys) {
        if (libraryId === null) delete next[key]
        else next[key] = libraryId
      }
      return next
    })
    return true
  }, [])

  return { libraries, assignments, loading, error, refresh, create, rename, remove, assign }
}

export type LibraryState = ReturnType<typeof useLibraryState>
