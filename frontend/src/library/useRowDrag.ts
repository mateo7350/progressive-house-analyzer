// Dragging a track to another place of the list. Where it goes comes from where the rows are laid out, not from the row
// under the pointer, which while the others slide is a different one at every moment: it moves once the pointer passes
// the middle of the other track. Near the top or the bottom edge the list scrolls on its own.
import { useEffect, useRef, useState, type DragEvent, type RefObject } from 'react'

/** How close to an edge the list starts to scroll, and the most it goes per frame. */
const EDGE = 80
const pace = (past: number): number => Math.min(20, 3 + past / 5)

export function useRowDrag(scroller: RefObject<HTMLElement | null>, move: (from: number, to: number) => void) {
  const from = useRef<number | null>(null)
  const speed = useRef(0)
  const [dragging, setDragging] = useState<string | null>(null)

  useEffect(() => {
    if (dragging === null) return
    let frame = 0
    const step = () => {
      if (speed.current && scroller.current) scroller.current.scrollTop += speed.current
      frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [dragging, scroller])

  const start = (index: number, id: string): void => { from.current = index; setDragging(id) }
  const end = (): void => { from.current = null; speed.current = 0; setDragging(null) }

  const over = (e: DragEvent): void => {
    const at = from.current
    const box = scroller.current
    if (at === null || !box) return
    e.preventDefault()
    const area = box.getBoundingClientRect()
    const top = area.top + EDGE
    const bottom = Math.min(area.bottom, window.innerHeight) - EDGE
    speed.current = e.clientY < top ? -pace(top - e.clientY) : e.clientY > bottom ? pace(e.clientY - bottom) : 0

    const table = box.querySelector<HTMLTableElement>('[data-playlist-table]')
    if (!table) return
    // one body per track: its height is its place, also while it is sliding
    const y = e.clientY - table.getBoundingClientRect().top
    let foot = table.tHead?.offsetHeight ?? 0
    const blocks = [...table.tBodies].map((body) => ({ head: foot, foot: (foot += body.offsetHeight) }))
    const found = blocks.findIndex((b) => y < b.foot)
    const to = found === -1 ? blocks.length - 1 : found
    const block = blocks[to]
    if (!block || to === at) return
    const past = y - (block.head + block.foot) / 2
    if (to > at ? past < -2 : past > 2) return
    from.current = to
    move(at, to)
  }

  return { dragging, start, end, over }
}
