import type { ReactNode } from 'react'
import { useIsPresent } from 'motion/react'
import * as m from 'motion/react-m'
import { useTiming } from '../useTiming'

/** A box that opens downwards and folds away, inside an `AnimatePresence`. Folding away it can no longer be pressed. */
export function Folding({ children }: { children: ReactNode }) {
  const here = useIsPresent()
  const { base } = useTiming()
  return (
    <m.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={base}
      style={{ overflow: 'hidden', pointerEvents: here ? undefined : 'none' }}>
      {children}
    </m.div>
  )
}
