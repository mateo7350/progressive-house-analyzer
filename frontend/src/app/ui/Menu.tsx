import { Fragment, useEffect, useLayoutEffect, useRef, useState, type ButtonHTMLAttributes, type ComponentType, type KeyboardEvent, type ReactNode, type Ref } from 'react'
import { createPortal } from 'react-dom'
import { Check, ChevronLeft, ChevronRight } from './icons'
import { AnimatePresence, useIsPresent } from 'motion/react'
import * as m from 'motion/react-m'
import { Button } from './Button'

export type MenuItem = {
  id: string
  label: string
  detail?: string | undefined
  icon?: ComponentType | undefined
  /** at the right of the item, e.g. how many tracks a playlist has */
  count?: number | undefined
  /** at the right of the item, in words: why it cannot be pressed */
  aside?: string | undefined
  disabled?: boolean | undefined
  /** an option that is on or off: the item is drawn with its tick */
  checked?: boolean | undefined
  /** a title over this item and the ones after it */
  heading?: string | undefined
  /** a line over this item: what follows is another kind of thing */
  separated?: boolean | undefined
  /** a second step inside the same menu: the item opens it instead of doing something */
  sub?: MenuPage | undefined
  onSelect?: (() => void) | undefined
}

type MenuPage = { title: string; items: MenuItem[]; note?: string | undefined }

/** What the menu is about, on top of it: its icon, its name and where it is. */
export type MenuHeader = { icon: ComponentType; name: string; where: string }

const ITEMS = '[role^="menuitem"]:not(:disabled)'
/** Where each key takes the focus, from the item that has it. */
const MOVES: Record<string, ((at: number, count: number) => number) | undefined> = {
  ArrowDown: (at, count) => (at + 1) % count,
  ArrowUp: (at, count) => (at - 1 + count) % count,
  Home: () => 0,
  End: (_, count) => count - 1,
}

/** The open list. While it is closing it is only a picture: nothing on it can be pressed. */
function List({ ref, label, className, onKeyDown, children }: { ref: Ref<HTMLDivElement>; label: string; className: string; onKeyDown: (e: KeyboardEvent) => void; children: ReactNode }) {
  const here = useIsPresent()
  return (
    <m.div ref={ref} role={here ? 'menu' : undefined} aria-label={label} className={className} onKeyDown={onKeyDown}
      initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} style={{ pointerEvents: here ? undefined : 'none' }}>
      {children}
    </m.div>
  )
}

/** Where a menu that opens beside its button goes: level with it, or upwards when it would not fit below. */
function besidePlace(button: HTMLElement, menu: HTMLElement): { top: number; left: number } {
  const at = button.getBoundingClientRect()
  const bars = Number.parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--pha-status-h')) || 0
  const floor = window.innerHeight - bars - 8
  const level = at.top - 6
  const top = level + menu.offsetHeight <= floor ? level : Math.max(8, Math.min(at.bottom + 6, floor) - menu.offsetHeight)
  const right = at.right + 8
  return { top, left: right + menu.offsetWidth <= window.innerWidth - 8 ? right : Math.max(8, at.left - menu.offsetWidth - 8) }
}

/** The app's menu: a button and what it opens. Arrows move; Escape and choosing give the focus back to the button.
 *  `beside` opens it to the right of its row, over everything, so no scrolling column can cut it. */
export function Menu({ label, trigger, items, header, up, left, beside, kind, ...rest }: {
  label: string; trigger: ReactNode; items: MenuItem[]; header?: MenuHeader | undefined; up?: boolean; left?: boolean; beside?: boolean; kind?: 'primary' | 'secondary' | 'text'
} & ButtonHTMLAttributes<HTMLButtonElement>) {
  const [open, setOpen] = useState(false)
  // the item whose second step is showing
  const [step, setStep] = useState<string | null>(null)
  const [place, setPlace] = useState<{ top: number; left: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const cameFrom = useRef<string | null>(null)
  const page = step === null ? undefined : items.find((i) => i.id === step)?.sub

  const close = (): void => { setOpen(false); setStep(null) }
  const shut = (): void => { close(); button.current?.focus({ preventScroll: true }) }

  useLayoutEffect(() => {
    setPlace(open && beside && button.current && box.current ? besidePlace(button.current, box.current) : null)
  }, [open, beside, step])
  const placed = !beside || place !== null
  useEffect(() => {
    if (!open || !placed) return
    const list = box.current
    const back = cameFrom.current === null ? null : list?.querySelector<HTMLButtonElement>(`[data-menu="${cameFrom.current}"]`)
    const first = list?.querySelector<HTMLButtonElement>(`${ITEMS}:not([data-menu-back])`)
    ;(step === null && back ? back : first)?.focus({ preventScroll: true })
  }, [open, step, placed])
  // a menu that floats over the page would be left behind if its button moved away: then it closes. A scroll of
  // something else on the screen does not move it
  useEffect(() => {
    if (!open || !beside) return
    const at = button.current?.getBoundingClientRect()
    const gone = (): void => { setOpen(false); setStep(null) }
    const scrolled = (): void => {
      const now = button.current?.getBoundingClientRect()
      if (!at || !now || Math.abs(now.top - at.top) > 1 || Math.abs(now.left - at.left) > 1) gone()
    }
    window.addEventListener('scroll', scrolled, true)
    window.addEventListener('resize', gone)
    return () => { window.removeEventListener('scroll', scrolled, true); window.removeEventListener('resize', gone) }
  }, [open, beside])

  const goBack = (): void => { cameFrom.current = step; setStep(null) }
  const press = (item: MenuItem): void => {
    if (item.sub) { setStep(item.id); return }
    shut()
    item.onSelect?.()
  }

  const onKeyDown = (e: KeyboardEvent): void => {
    e.stopPropagation() // keys pressed in the menu are not the screen's shortcuts
    // a floating menu is at the end of the page: the Tab key goes on from its button, not from there
    if (e.key === 'Tab') { if (beside) { e.preventDefault(); shut() } else close(); return }
    if (e.key === 'Escape') { e.preventDefault(); shut(); return }
    if (e.key === 'ArrowLeft' && step !== null) { e.preventDefault(); goBack(); return }
    const focused = document.activeElement as HTMLButtonElement
    if (e.key === 'ArrowRight' && step === null) {
      const sub = items.find((i) => i.id === focused.dataset.menu)
      if (sub?.sub) { e.preventDefault(); setStep(sub.id) }
      return
    }
    const move = MOVES[e.key]
    if (!move) return
    e.preventDefault()
    const all = [...box.current?.querySelectorAll<HTMLButtonElement>(ITEMS) ?? []]
    const next = move(all.indexOf(focused), all.length)
    all[next]?.focus()
  }

  const shown = page?.items ?? items
  const HeaderIcon = header?.icon
  const list = (
    <AnimatePresence>
      {open && (
        <List ref={box} label={label} className={['pha-menu', up && 'pha-menu-up', left && 'pha-menu-left', beside && 'pha-menu-floating'].filter(Boolean).join(' ')} onKeyDown={onKeyDown}>
          {page ? (
            <>
              <button type="button" role="menuitem" data-menu-back className="pha-menu-item" onClick={goBack}>
                <ChevronLeft aria-hidden /><b>{page.title}</b>
              </button>
              <div className="pha-menu-line" role="separator" />
            </>
          ) : header && HeaderIcon && (
            <>
              <div className="pha-menu-head" role="presentation">
                <HeaderIcon />
                <span className="pha-menu-two"><b>{header.name}</b><small>{header.where}</small></span>
              </div>
              <div className="pha-menu-line" role="separator" />
            </>
          )}
          {shown.map((item) => {
            const { id, label: text, detail, count, aside, disabled, checked, heading, separated, sub, icon: Icon } = item
            return (
              <Fragment key={id}>
                {heading && <div className="pha-menu-heading" role="presentation">{heading}</div>}
                {separated && <div className="pha-menu-line" role="separator" />}
                <button type="button" role={checked === undefined ? 'menuitem' : 'menuitemradio'} aria-checked={checked} aria-haspopup={sub ? 'menu' : undefined} disabled={disabled} data-menu={id} className="pha-menu-item" onClick={() => press(item)}>
                  {checked !== undefined && <span className="pha-menu-check">{checked && <Check aria-hidden />}</span>}
                  {Icon && <Icon />}{detail ? <span className="pha-menu-two">{text}<small>{detail}</small></span> : text}
                  {count !== undefined && <span className="pha-menu-count">{count}</span>}
                  {aside && <span className="pha-menu-count">{aside}</span>}
                  {sub && <span className="pha-menu-count"><ChevronRight aria-hidden /></span>}
                </button>
              </Fragment>
            )
          })}
          {page?.note && (
            <>
              <div className="pha-menu-line" role="separator" />
              <div className="pha-menu-note" role="presentation">{page.note}</div>
            </>
          )}
        </List>
      )}
    </AnimatePresence>
  )

  const outside = open && <div className="pha-menu-outside" onClick={close} />
  return (
    <div style={{ position: 'relative' }}>
      <Button ref={button} aria-haspopup="menu" aria-expanded={open} aria-label={label} title={label} onClick={() => { cameFrom.current = null; if (open) close(); else setOpen(true) }} {...(kind ? { kind } : {})} {...rest}>{trigger}</Button>
      {beside
        ? createPortal(<>{outside}<div style={{ position: 'fixed', zIndex: 30, top: place?.top ?? 0, left: place?.left ?? 0, visibility: open && !place ? 'hidden' : undefined }}>{list}</div></>, document.body)
        : <>{outside}{list}</>}
    </div>
  )
}
