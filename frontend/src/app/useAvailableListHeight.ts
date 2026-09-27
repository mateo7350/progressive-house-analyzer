// Shared by every scrollable list/table in the app (Library's table, Prepare's Finder/Review/Pipeline lists) so
// they all size themselves the same way: real available screen space below the list's own top, not a guessed
// fixed number - and each keeps its OWN internal scrollbar instead of growing the whole page taller or shorter
// depending on how many rows it happens to have. Originally written for ReviewSection.tsx's "Para revisar" list
// (see its own history); moved here so Library/Pipeline/Finder can share it instead of guessing their own numbers.
import { useEffect, useState, type RefObject } from 'react'

/** Height (px) the list can use before it would run off the bottom of the window. Recomputed on window resize and
 * whenever `sectionRef`'s own layout changes size (e.g. a filter-chip row wrapping to a different number of lines
 * at a different window width shifts the list's own top) via a ResizeObserver. A fixed height (not stretched to
 * match a detail pane next to it) so the list keeps its own scrollbar and doesn't resize just because something
 * beside it happens to be taller or shorter. */
export function useAvailableListHeight(sectionRef: RefObject<HTMLElement | null>, listRef: RefObject<HTMLElement | null>, min = 240) {
  const [height, setHeight] = useState(520)
  useEffect(() => {
    const recompute = () => {
      const top = listRef.current?.getBoundingClientRect().top
      if (top === undefined) return
      setHeight(Math.max(min, Math.round(window.innerHeight - top - 16))) // 16px of breathing room at the bottom
    }
    recompute()
    window.addEventListener('resize', recompute)
    const ro = sectionRef.current ? new ResizeObserver(recompute) : null
    if (sectionRef.current && ro) ro.observe(sectionRef.current)
    return () => {
      window.removeEventListener('resize', recompute)
      ro?.disconnect()
    }
  }, [sectionRef, listRef, min])
  return height
}
