// What the two «Producción» games keep in localStorage: the memory of what already sounded (one for both), the last
// options and the records. Nothing here is ever a reason to fail.
import { memoriaNueva, type Memoria } from '../sound/rondas'

const MEMORY_KEY = 'mixtrainer.production.memory'

export const SOUND_LEVELS = ['2-4', '4-6', '5-8'] as const
export type SoundLevel = (typeof SOUND_LEVELS)[number]
/** What «¿Qué cambió?» trains, from the easiest to the hardest. */
export const CHANGE_KINDS = ['parts', 'knobs4', 'knobs8'] as const
export type ChangeKind = (typeof CHANGE_KINDS)[number]

const SOUND_RECORD = 'mixtrainer.whatSounds.highscore.'
const CHANGE_RECORD = 'mixtrainer.whatChanged.highscore.'

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v)
const isDue = (v: unknown): boolean => isObject(v) && typeof v.k === 'string' && typeof v.en === 'number'

function isMemory(v: unknown): v is Memoria {
  if (!isObject(v) || !isObject(v.vistos) || !isObject(v.vuelve)) return false
  const { ultimo, vuelve } = v
  return Object.values(v.vistos).every((list) => Array.isArray(list))
    && (ultimo === null || (isObject(ultimo) && typeof ultimo.rit === 'string' && typeof ultimo.rp === 'string' && typeof ultimo.bpm === 'number'))
    && typeof v.cuenta === 'number' && typeof v.volvio === 'boolean'
    && Array.isArray(vuelve.partes) && vuelve.partes.every(isDue) && Array.isArray(vuelve.perillas) && vuelve.perillas.every(isDue)
}

function read(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    // best effort only
  }
}

export function loadMemory(): Memoria {
  try {
    const saved: unknown = JSON.parse(read(MEMORY_KEY) ?? 'null')
    if (isMemory(saved)) return saved
  } catch {
    // unreadable: a new one
  }
  return memoriaNueva()
}

export const saveMemory = (memory: Memoria): void => write(MEMORY_KEY, JSON.stringify(memory))

/** «Empezar de cero»: the memory goes, the records stay. */
export function forgetProductionMemory(): void {
  try {
    localStorage.removeItem(MEMORY_KEY)
  } catch {
    // best effort only
  }
}

export function getChoice<T extends string>(key: string, options: readonly T[], fallback: T): T {
  const saved = read(key)
  return options.find((o) => o === saved) ?? fallback
}

export const saveChoice = (key: string, value: string): void => write(key, value)

const numberAt = (key: string): number => {
  const value = Number.parseInt(read(key) ?? '', 10)
  return Number.isFinite(value) && value > 0 ? value : 0
}

export const soundRecord = (level: SoundLevel): number => numberAt(SOUND_RECORD + level)
export const changeRecord = (kind: ChangeKind): number => numberAt(CHANGE_RECORD + kind)

/** Only a game that played its ten rounds reports. */
export function reportSoundRecord(level: SoundLevel, score: number): void {
  if (score > soundRecord(level)) write(SOUND_RECORD + level, String(score))
}
export function reportChangeRecord(kind: ChangeKind, score: number): void {
  if (score > changeRecord(kind)) write(CHANGE_RECORD + kind, String(score))
}

/** The one record a menu card shows: the highest; on a tie, the one of the harder option. */
export function bestRecord<T>(options: readonly T[], record: (option: T) => number): { option: T; value: number } | null {
  let best: { option: T; value: number } | null = null
  for (const option of options) {
    const value = record(option)
    if (value > 0 && (!best || value >= best.value)) best = { option, value }
  }
  return best
}
