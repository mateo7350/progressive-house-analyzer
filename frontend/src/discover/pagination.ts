// Pure pagination helper (Discover V2, docs/DISCOVER_V2_SEARCH_ARCHITECTURE.md §2).
// UI pagination is deliberately decoupled from the backend candidate pool -
// the pool can be arbitrarily large; only the visible slice is capped.

export const PAGE_SIZE = 16

export interface PageWindow<T> {
  totalPages: number
  currentPage: number
  visible: T[]
}

/** Pure: clamps `page` into [1, totalPages] and slices `items` accordingly.
 * An empty list still yields totalPages=1 / currentPage=1 / visible=[] -
 * never 0 pages, so "Page 1 / 1" is always a valid thing to render. */
export function paginate<T>(items: T[], page: number, pageSize: number = PAGE_SIZE): PageWindow<T> {
  const totalPages = Math.max(1, Math.ceil(items.length / pageSize))
  const currentPage = Math.min(Math.max(1, page), totalPages)
  const start = (currentPage - 1) * pageSize
  return { totalPages, currentPage, visible: items.slice(start, start + pageSize) }
}
