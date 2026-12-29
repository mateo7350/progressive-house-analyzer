// «Cambiar el orden» of a Rekordbox playlist: the draft the person edits (move a track up or down, take one out, put
// it back) and what the screen says about it. Nothing here writes anything; the write is one call with the final order.

export interface OrderDraft {
  /** the order Rekordbox has right now (what the screen showed when it opened) */
  original: string[]
  /** the order the person wants; a track taken out is not in here */
  order: string[]
}

export const startDraft = (original: string[]): OrderDraft => ({ original: [...original], order: [...original] })

/** A playlist with the same track twice cannot be edited (the writer would have to drop one). */
export const hasRepeats = (ids: string[]): boolean => new Set(ids).size !== ids.length

export function move(draft: OrderDraft, index: number, by: -1 | 1): OrderDraft {
  const to = index + by
  if (index < 0 || index >= draft.order.length || to < 0 || to >= draft.order.length) return draft
  const order = [...draft.order]
  ;[order[index], order[to]] = [order[to] as string, order[index] as string]
  return { ...draft, order }
}

/** Dragging: the track at `from` goes to the place `to`; the ones between make room. */
export function moveTo(draft: OrderDraft, from: number, to: number): OrderDraft {
  if (from === to || from < 0 || to < 0 || from >= draft.order.length || to >= draft.order.length) return draft
  const order = [...draft.order]
  const [taken] = order.splice(from, 1)
  order.splice(to, 0, taken as string)
  return { ...draft, order }
}

export function take(draft: OrderDraft, index: number): OrderDraft {
  if (index < 0 || index >= draft.order.length) return draft
  return { ...draft, order: draft.order.filter((_, i) => i !== index) }
}

/** A track taken out goes back where it was (after the track that used to come before it, if that one is still here). */
export function putBack(draft: OrderDraft, id: string): OrderDraft {
  if (draft.order.includes(id) || !draft.original.includes(id)) return draft
  const before = draft.original.slice(0, draft.original.indexOf(id)).reverse().find((x) => draft.order.includes(x))
  const at = before === undefined ? 0 : draft.order.indexOf(before) + 1
  const order = [...draft.order]
  order.splice(at, 0, id)
  return { ...draft, order }
}

export const removedIds = (draft: OrderDraft): string[] => draft.original.filter((id) => !draft.order.includes(id))

export const isDirty = (draft: OrderDraft): boolean => draft.order.length !== draft.original.length || draft.order.some((id, i) => id !== draft.original[i])

/** How many of the tracks that stay were moved (a track taken out is counted apart): the fewest that have to move to get
 *  from one order to the other. Moving one track from the end to the start is «1», not every row that slid down. */
export function movedCount(draft: OrderDraft): number {
  const place = new Map(draft.original.map((id, i) => [id, i]))
  // the longest run of tracks that kept their order among themselves: those did not move
  const ends: number[] = []
  for (const id of draft.order) {
    const at = place.get(id)
    if (at === undefined) continue
    let low = 0
    let high = ends.length
    while (low < high) {
      const mid = (low + high) >> 1
      if ((ends[mid] as number) < at) low = mid + 1
      else high = mid
    }
    ends[low] = at
  }
  return draft.order.filter((id) => place.has(id)).length - ends.length
}
