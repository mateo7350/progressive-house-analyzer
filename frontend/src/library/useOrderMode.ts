// «Cambiar el orden»: the draft of one playlist and how its write is going. It lives in AppShell, so it is still there
// after a visit to another section, and reading Rekordbox again does not step on it. The draft's rules are in
// playlistOrderLogic.ts; the write is reviewApi.playlistEdit (all-or-nothing, with a backup, and read back, in Python),
// which refuses when Rekordbox no longer has the order the draft started from.
import { useState } from 'react'
import { reviewApi } from '../prepare/reviewApi'
import { isDirty, startDraft, type OrderDraft } from './playlistOrderLogic'
import { writeFailure, type WriteFailure } from './writeFailure'
import { T } from '../texts'

export interface Ordered {
  playlistId: string
  name: string
  draft: OrderDraft
  saving: boolean
  failure: WriteFailure | null
  /** the person tried to leave with changes */
  blocked: boolean
}

export function useOrderMode() {
  const [mode, setMode] = useState<Ordered | null>(null)
  // the last order written and read back, to say so
  const [saved, setSaved] = useState<{ name: string; count: number } | null>(null)

  const enter = (playlistId: string, name: string, contentIds: string[]): void => {
    setSaved(null)
    setMode({ playlistId, name, draft: startDraft(contentIds), saving: false, failure: null, blocked: false })
  }
  const exit = (): void => setMode(null)
  const change = (next: (draft: OrderDraft) => OrderDraft): void =>
    setMode((now) => (now && !now.saving ? { ...now, draft: next(now.draft), blocked: false } : now))
  const block = (): void => setMode((now) => now && { ...now, blocked: true })
  /** Rekordbox has another content by now: a draft nobody touched follows it. */
  const follow = (contentIds: string[]): void =>
    setMode((now) => (now && !now.saving && !isDirty(now.draft) && now.draft.original.join() !== contentIds.join()
      ? { ...now, draft: startDraft(contentIds) } : now))

  const save = async (onSaved: (playlistId: string, order: string[]) => void): Promise<void> => {
    if (!mode || mode.saving) return
    const { playlistId, name, draft } = mode
    setMode({ ...mode, saving: true, failure: null, blocked: false })
    const res = await reviewApi.playlistEdit(playlistId, draft.order, draft.original)
    if (!res.ok) {
      const failure = writeFailure(res, T.library.biblio.noSeGuardo, T.library.biblio.noSeCambio)
      setMode((now) => now && { ...now, saving: false, failure })
      return
    }
    onSaved(playlistId, res.data.order)
    setMode(null)
    setSaved({ name, count: res.data.order.length })
  }

  return { mode, saved, enter, exit, change, block, follow, save, closeSaved: () => setSaved(null) }
}

export type OrderMode = ReturnType<typeof useOrderMode>
