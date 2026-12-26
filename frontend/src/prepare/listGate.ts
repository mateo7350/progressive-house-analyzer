// A track list read while something is being saved can catch that track half-way (the answer stored, its plan not
// recalculated yet) and would put «Preparando el track» where its question was, for as long as the next list takes. Such a
// list is thrown away: whoever saves asks for the list again afterwards.
export interface ListGate {
  /** Call when a save starts; the function it returns, when the server has answered. */
  saving: () => () => void
  /** Call when a list is asked for; the function it returns says, on arrival, whether it can be shown. */
  asking: () => () => boolean
  /** Call when a list is asked for; the function it returns says, on arrival, whether it still counts. Once something is
   *  on screen only the last one asked does, whatever order they arrive in; before that, the first to arrive does, so
   *  opening the app does not wait for a second read. */
  latest: () => () => boolean
  /** Call when a list has been put on screen. */
  shown: () => void
}

export function listGate(): ListGate {
  let running = 0
  let finished = 0
  let asked = 0
  let anyShown = false
  return {
    saving: () => {
      running++
      return () => { running--; finished++ }
    },
    asking: () => {
      const before = finished
      return () => running === 0 && finished === before
    },
    latest: () => {
      const mine = ++asked
      return () => mine === asked || !anyShown
    },
    shown: () => { anyShown = true },
  }
}
