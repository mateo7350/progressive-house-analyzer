// The sound of the mix on screen: one player per mix, filled while it is being marked and closed on leaving it.
import { useCallback, useEffect, useRef, useState } from 'react'
import { FitPlayer, NoAudio, type Wanted } from './fitSound'

export type SoundState =
  | { kind: 'loading' }
  | { kind: 'ready'; adrift: ReturnType<FitPlayer['adrift']> }
  | { kind: 'missing'; deck: 'A' | 'B' }
  | { kind: 'error' }

/** `mix`: what changes when another mix starts. `wanted`: how much of both tracks has to be there; null, no mix. */
export function useFitSound(mix: string, wanted: Wanted | null): { sound: SoundState; player: () => FitPlayer | null } {
  const [sound, setSound] = useState<SoundState>({ kind: 'loading' })
  const ref = useRef<FitPlayer | null>(null)
  const want = useRef(wanted)
  want.current = wanted
  const key = wanted ? `${wanted.a.id} ${wanted.b.id} ${wanted.fromA} ${wanted.toB}` : ''

  useEffect(() => {
    if (!mix) return
    const player = new FitPlayer()
    ref.current = player
    return () => {
      ref.current = null
      player.close()
    }
  }, [mix])

  useEffect(() => {
    const player = ref.current
    if (!player || !want.current) return
    let current = true
    setSound({ kind: 'loading' })
    player.load(want.current).then(
      () => { if (current) setSound({ kind: 'ready', adrift: player.adrift() }) },
      (error: unknown) => {
        if (!current) return
        if (error instanceof NoAudio) setSound({ kind: 'missing', deck: error.deck })
        else {
          console.error(error)
          setSound({ kind: 'error' })
        }
      },
    )
    return () => { current = false }
  }, [mix, key])

  return { sound, player: useCallback(() => ref.current, []) }
}
