// The section marks of a track while «Guardar y seguir» has not been pressed yet: kept on disk the moment each one is
// made, so a closed or crashed browser loses nothing. A draft is only what the screen shows again - no plan, question or
// write ever reads it. One small file per track in data/section_drafts/.
import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const KINDS = ['intro_buildup', 'buildup_main', 'main_builddown', 'builddown_outro'] as const

type DraftSlot = { status: 'sin_marcar' } | { status: 'no_existe' } | { status: 'marcado'; ms: number }
export type Draft = Record<(typeof KINDS)[number], DraftSlot>

export interface SectionDrafts {
  read: (contentId: string) => Draft | null
  /** ``null`` forgets the draft. */
  write: (contentId: string, draft: Draft | null) => void
}

/** The four transitions and nothing else, or null if ``value`` is not that. */
export function parseDraft(value: unknown): Draft | null {
  if (!value || typeof value !== 'object') return null
  const out = {} as Draft
  for (const kind of KINDS) {
    const slot = (value as Record<string, unknown>)[kind] as { status?: unknown; ms?: unknown } | undefined
    if (slot?.status === 'sin_marcar' || slot?.status === 'no_existe') out[kind] = { status: slot.status }
    else if (slot?.status === 'marcado' && typeof slot.ms === 'number' && Number.isFinite(slot.ms) && slot.ms >= 0) out[kind] = { status: 'marcado', ms: slot.ms }
    else return null
  }
  return out
}

/** ``contentId`` must already be validated (SAFE_KEY): it becomes a file name. */
export function createSectionDrafts(dir: string): SectionDrafts {
  const file = (contentId: string) => join(dir, `${contentId}.json`)
  return {
    read(contentId) {
      try {
        return parseDraft(JSON.parse(readFileSync(file(contentId), 'utf8')))
      } catch {
        return null // no draft, or an unreadable one: nothing to bring back
      }
    },
    write(contentId, draft) {
      if (draft === null) return rmSync(file(contentId), { force: true })
      mkdirSync(dir, { recursive: true })
      const tmp = `${file(contentId)}.tmp`
      writeFileSync(tmp, JSON.stringify(draft), 'utf8')
      renameSync(tmp, file(contentId))
    },
  }
}
