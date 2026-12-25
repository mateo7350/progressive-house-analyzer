import type { ReactNode } from 'react'
import { LazyMotion, MotionConfig, domMax } from 'motion/react'
import { useTiming } from './useTiming'

/** The movement library, loaded once with its features built in (`m.div` is what components use; `strict` refuses the
 *  heavier `motion.div`). With the system's «reducir movimiento» every change is instant. */
export default function MotionRoot({ children }: { children: ReactNode }) {
  const { base } = useTiming()
  return (
    <LazyMotion features={domMax} strict>
      <MotionConfig reducedMotion="user" transition={base}>{children}</MotionConfig>
    </LazyMotion>
  )
}
