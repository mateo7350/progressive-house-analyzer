// The loop playlists as the rule gives them now - read only when a screen shows them (building it takes a few seconds).
import { useCallback, useEffect, useState } from 'react'
import { reviewApi } from './reviewApi'
import type { LoopPlaylistsState } from '../api/reviewSchemas'

export interface LoopState {
  state: LoopPlaylistsState | null
  error: string | null
  reload: () => Promise<void>
}

export function useLoopState(needed: boolean): LoopState {
  const [state, setState] = useState<LoopPlaylistsState | null>(null)
  const [error, setError] = useState<string | null>(null)
  const reload = useCallback(async () => {
    const res = await reviewApi.loopPlaylistsState()
    if (res.ok) { setState(res.data); setError(null) }
    else setError(res.message)
  }, [])
  useEffect(() => { if (needed) void reload() }, [needed, reload])
  return { state, error, reload }
}
