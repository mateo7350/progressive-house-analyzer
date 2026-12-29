import { useReducedMotion } from 'motion/react'
import { timing } from './theme'

const seconds = (duration: string): number => Number.parseInt(duration, 10) / 1000
const curve = timing.ease.match(/[\d.]+/g)!.map(Number) as [number, number, number, number]

const still = { duration: 0 }
const base = { duration: seconds(timing.base), ease: curve }
/** a cue moving or appearing to explain a change: it waits for what contains it to be in place */
const explain = { duration: seconds(timing.explain), delay: seconds(timing.base), ease: curve }

/** a row going from one folder to another: far enough to be followed with the eye */
const travel = { duration: seconds(timing.explain), ease: curve }

/** something leaving a screen that is still coming in waits for it, or it would not be seen */
const after = { ...base, delay: seconds(timing.base) }

/** The movements, all instant with the system's «reducir movimiento». A component that gives its own
 *  `transition` must take it from here: the general setting only stops slides on its own, not widths or heights. */
export function useTiming() {
  return useReducedMotion() ? { base: still, explain: still, after: still, travel: still } : { base, explain, after, travel }
}
