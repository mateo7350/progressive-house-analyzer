import { Fragment, useEffect, useRef, useState, type ButtonHTMLAttributes, type ComponentType, type KeyboardEvent, type ReactNode, type Ref } from 'react'
import { Check } from 'lucide-react'
import { AnimatePresence, useIsPresent } from 'motion/react'
import * as m from 'motion/react-m'
import { Button } from './Button'

export type MenuItem = {
  id: string
  label: string
  detail?: string | undefined
  icon?: ComponentType<{ size?: number }> | undefined
  /** at the right of the item, e.g. how many tracks a playlist has */
  count?: number | undefined
  /** an option that is on or off: the item is drawn with its tick */
  checked?: boolean | undefined
  /** a title over this item and the ones after it */
  heading?: string | undefined
  /** a line over this item: what follows is another kind of thing */
  separated?: boolean | undefined
  onSelect: () => void
}

const ITEMS = '[role^="menuitem"]'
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

/** The app's menu: a button and what it opens. Arrows move; Escape and choosing give the focus back to the button. */
export function Menu({ label, trigger, items, up, left, kind, ...rest }: { label: string; trigger: ReactNode; items: MenuItem[]; up?: boolean; left?: boolean; kind?: 'primary' | 'secondary' | 'text' } & ButtonHTMLAttributes<HTMLButtonElement>) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  useEffect(() => { if (open) box.current?.querySelector<HTMLButtonElement>(ITEMS)?.focus({ preventScroll: true }) }, [open])

  const onKeyDown = (e: KeyboardEvent): void => {
    e.stopPropagation() // keys pressed in the menu are not the screen's shortcuts
    if (e.key === 'Tab') { setOpen(false); return }
    if (e.key === 'Escape') { e.preventDefault(); setOpen(false); button.current?.focus(); return }
    const move = MOVES[e.key]
    if (!move) return
    e.preventDefault()
    const all = [...box.current?.querySelectorAll<HTMLButtonElement>(ITEMS) ?? []]
    const next = move(all.indexOf(document.activeElement as HTMLButtonElement), all.length)
    all[next]?.focus()
  }

  return (
    <div style={{ position: 'relative' }}>
      <Button ref={button} aria-haspopup="menu" aria-expanded={open} aria-label={label} title={label} onClick={() => setOpen((v) => !v)} {...(kind ? { kind } : {})} {...rest}>{trigger}</Button>
      {open && <div className="pha-menu-outside" onClick={() => setOpen(false)} />}
      <AnimatePresence>
        {open && (
          <List ref={box} label={label} className={['pha-menu', up && 'pha-menu-up', left && 'pha-menu-left'].filter(Boolean).join(' ')} onKeyDown={onKeyDown}>
            {items.map(({ id, label: text, detail, count, checked, heading, separated, icon: Icon, onSelect }) => (
              <Fragment key={id}>
                {heading && <div className="pha-menu-heading" role="presentation">{heading}</div>}
                {separated && <div className="pha-menu-line" role="separator" />}
                <button type="button" role={checked === undefined ? 'menuitem' : 'menuitemradio'} aria-checked={checked} data-menu={id} className="pha-menu-item" onClick={() => { setOpen(false); button.current?.focus({ preventScroll: true }); onSelect() }}>
                  {checked !== undefined && <span className="pha-menu-check">{checked && <Check size={14} aria-hidden />}</span>}
                  {Icon && <Icon size={14} />}{detail ? <span className="pha-menu-two">{text}<small>{detail}</small></span> : text}
                  {count !== undefined && <span className="pha-menu-count">{count}</span>}
                </button>
              </Fragment>
            ))}
          </List>
        )}
      </AnimatePresence>
    </div>
  )
}
