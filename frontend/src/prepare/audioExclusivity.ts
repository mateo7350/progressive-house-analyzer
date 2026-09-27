// "Only one audio clip plays at a time" registry, shared across the whole Prepare page - "Vocales" and "Para
// revisar" both mount under the same AudioExclusivityContext.Provider (see PrepareView.tsx), so playing a clip in
// either section always pauses whatever clip was playing in the other. Pure enough to keep separate from any one
// section's file: no section-specific knowledge here, just a registry of "pause" callbacks keyed by an opaque id.
import { createContext, useContext, useMemo, useRef } from 'react'
import { othersToPause } from './vocalLogic'

export interface AudioExclusivity {
  notifyPlaying: (id: string) => void
  register: (id: string, pause: () => void) => void
  unregister: (id: string) => void
}

export const AudioExclusivityContext = createContext<AudioExclusivity | null>(null)

/** One registry instance per Prepare page - create it once (in PrepareView) and provide it down to every section. */
export function useAudioExclusivity(): AudioExclusivity {
  const registry = useRef(new Map<string, () => void>())
  return useMemo(
    () => ({
      register: (id: string, pause: () => void) => {
        registry.current.set(id, pause)
      },
      unregister: (id: string) => {
        registry.current.delete(id)
      },
      notifyPlaying: (id: string) => {
        for (const otherId of othersToPause([...registry.current.keys()], id)) registry.current.get(otherId)?.()
      },
    }),
    [],
  )
}

/** Convenience accessor for a single player: register/unregister its pause callback under `id`, and call this
 * whenever it starts playing. `exclusivity` is null outside a Provider (never happens in practice here, but every
 * caller stays safe without one - e.g. in isolation during future testing). */
export function useAudioExclusivityContext(): AudioExclusivity | null {
  return useContext(AudioExclusivityContext)
}
