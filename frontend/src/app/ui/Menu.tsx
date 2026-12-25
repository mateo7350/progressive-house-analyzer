import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ComponentType, type KeyboardEvent, type ReactNode } from 'react'
import { Button } from './Button'

export type MenuItem = { id: string; label: string; detail?: string | undefined; icon?: ComponentType<{ size?: number }> | undefined; onSelect: () => void }

const ITEMS = '[role="menuitem"]'
/** Where each key takes the focus, from the item that has it. */
const MOVES: Record<string, ((at: number, count: number) => number) | undefined> = {
  ArrowDown: (at, count) => (at + 1) % count,
  ArrowUp: (at, count) => (at - 1 + count) % count,
  Home: () => 0,
  End: (_, count) => count - 1,
}

/** The app's menu: a button and what it opens. Arrows move, Escape closes and gives the focus back to the button. */
export function Menu({ label, trigger, items, ...rest }: { label: string; trigger: ReactNode; items: MenuItem[] } & ButtonHTMLAttributes<HTMLButtonElement>) {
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
      <Button ref={button} aria-haspopup="menu" aria-expanded={open} aria-label={label} title={label} onClick={() => setOpen((v) => !v)} {...rest}>{trigger}</Button>
      {open && (
        <>
          <div className="pha-menu-outside" onClick={() => setOpen(false)} />
          <div ref={box} role="menu" aria-label={label} className="pha-menu" onKeyDown={onKeyDown}>
            {items.map(({ id, label: text, detail, icon: Icon, onSelect }) => (
              <button type="button" role="menuitem" key={id} data-menu={id} className="pha-menu-item" onClick={() => { setOpen(false); onSelect() }}>
                {Icon && <Icon size={14} />}{detail ? <span className="pha-menu-two">{text}<small>{detail}</small></span> : text}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
