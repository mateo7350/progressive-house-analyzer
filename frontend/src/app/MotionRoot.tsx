import type { ReactNode } from 'react'
import { LazyMotion, MotionConfig, domMax, useReducedMotion } from 'motion/react'
import { timing } from './theme'

const seconds = (duration: string): number => Number.parseInt(duration, 10) / 1000
const curve = timing.ease.match(/[\d.]+/g)!.map(Number) as [number, number, number, number]

/** The movement library, loaded once with its features built in (`m.div` is what components use; `strict` refuses the
 *  heavier `motion.div`). With the system's «reducir movimiento» every change is instant. */
export default function MotionRoot({ children }: { children: ReactNode }) {
  const reduced = useReducedMotion()
  return (
    <LazyMotion features={domMax} strict>
      <MotionConfig reducedMotion="user" transition={reduced ? { duration: 0 } : { duration: seconds(timing.base), ease: curve }}>{children}</MotionConfig>
    </LazyMotion>
  )
}
