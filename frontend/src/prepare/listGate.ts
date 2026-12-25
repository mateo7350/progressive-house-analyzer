// A track list read while something is being saved can catch that track half-way (the answer stored, its plan not
// recalculated yet) and would put «Preparando el track» where its question was, for as long as the next list takes. Such a
// list is thrown away: whoever saves asks for the list again afterwards.
export interface ListGate {
  /** Call when a save starts; the function it returns, when the server has answered. */
  saving: () => () => void
  /** Call when a list is asked for; the function it returns says, on arrival, whether it can be shown. */
  asking: () => () => boolean
  /** Call when a list is asked for; the function it returns says whether no newer one has been asked for since: only the
   *  last one asked decides what shows and when the reading is over, whatever order they arrive in. */
  latest: () => () => boolean
}

export function listGate(): ListGate {
  let running = 0
  let finished = 0
  let asked = 0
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
      return () => mine === asked
    },
  }
}
