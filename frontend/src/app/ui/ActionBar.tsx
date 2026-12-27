import type { HTMLAttributes, ReactNode } from 'react'
import { useIsPresent } from 'motion/react'
import * as m from 'motion/react-m'

/** A bar of actions that comes in from below, inside an `AnimatePresence`. It sits above the status lines of the app. */
export function ActionBar({ children, ...rest }: { children: ReactNode } & Omit<HTMLAttributes<HTMLDivElement>, 'onAnimationStart' | 'onDrag' | 'onDragStart' | 'onDragEnd' | 'style'>) {
  const here = useIsPresent()
  return (
    <m.div {...rest} className="pha-bar" initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 24 }}
      style={{ pointerEvents: here ? undefined : 'none', marginBottom: 'var(--pha-status-h, 0px)' }}>
      {children}
    </m.div>
  )
}
