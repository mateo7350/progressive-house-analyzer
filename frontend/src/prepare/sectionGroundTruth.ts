// Section Ground Truth - data model, derivation, and validation, per
// docs/SECTION_GROUND_TRUTH_V1.md. Pure logic only, no React/DOM - the
// same "engine file" pattern trainer/pivotMatchEngine.ts and
// trainer/freePivotEnergyEngine.ts already use, kept here under prepare/
// since this is a New Official Library / Prepare feature, not a Mix
// Trainer game (Game 4 doesn't exist yet - see that spec doc).
//
// Frozen rules this reuses without modification (docs/SECTION_GROUND_TRUTH_V1.md):
//   - boundaries store only { id, halfQuadratureIndex, label?, notes? } -
//     sections are ALWAYS derived, never stored, so duration can't drift
//     out of sync with its own boundaries.
//   - halfQuadratureIndex is an index into that track's own
//     HalfQuadratureGrid.positions[] (trainer/halfQuadratureGridData.ts,
//     imported unmodified - see SectionGroundTruthEditor.tsx).
//   - valid derived-section step counts: 1 (=0.5Q) or any even number
//     (=1Q, 2Q, 3Q, ...) - 1.5Q/2.5Q/etc. are not allowed for now.
//   - partial ground truth is allowed: UNANNOTATED_LEAD_IN before the
//     first boundary, UNANNOTATED_TAIL after the last - never invented.
import type { HalfQuadratureGrid } from '../data/halfQuadratureGridData'

export interface GroundTruthBoundary {
  id: string
  halfQuadratureIndex: number
  label?: string
  notes?: string
}

export interface SectionGroundTruth {
  trackId: string
  version: number
  gridSnapshot: { beatsPerStep: number; positionCount: number }
  boundaries: GroundTruthBoundary[]
  annotatedAt: string
  annotator?: string
  notes?: string
}

export interface DerivedSection {
  id: string
  index: number // 1-based, for "SECTION N" display
  startHalfQuadratureIndex: number
  endHalfQuadratureIndex: number
  durationQuadratures: number
  startLabel: string // e.g. "Q1", "Q3.5"
  endLabel: string
  startTimeSeconds: number
  endTimeSeconds: number
  label?: string
}

export const CURRENT_VERSION = 1

/** Q-label for a half-quadrature index: index 0 -> "Q1", index 1 -> "Q1.5",
 * index 2 -> "Q2", etc. (quadrature = floor(index/2) + 1, half if index is odd). */
export function halfQuadratureIndexToLabel(index: number): string {
  const quadrature = Math.floor(index / 2) + 1
  return index % 2 === 1 ? `Q${quadrature}.5` : `Q${quadrature}`
}

function sortedBoundaries(boundaries: GroundTruthBoundary[]): GroundTruthBoundary[] {
  return [...boundaries].sort((a, b) => a.halfQuadratureIndex - b.halfQuadratureIndex)
}

/** Derives the section list from consecutive boundary pairs - pure
 * function, safe to call on every render, never cached in the saved file
 * (docs/SECTION_GROUND_TRUTH_V1.md §1.1: "derive, don't store"). */
export function deriveSections(boundaries: GroundTruthBoundary[], grid: HalfQuadratureGrid): DerivedSection[] {
  const sorted = sortedBoundaries(boundaries)
  const sections: DerivedSection[] = []
  for (let i = 0; i < sorted.length - 1; i++) {
    const start = sorted[i]
    const end = sorted[i + 1]
    if (!start || !end) continue
    const steps = end.halfQuadratureIndex - start.halfQuadratureIndex
    sections.push({
      id: start.id,
      index: i + 1,
      startHalfQuadratureIndex: start.halfQuadratureIndex,
      endHalfQuadratureIndex: end.halfQuadratureIndex,
      durationQuadratures: steps / 2,
      startLabel: halfQuadratureIndexToLabel(start.halfQuadratureIndex),
      endLabel: halfQuadratureIndexToLabel(end.halfQuadratureIndex),
      startTimeSeconds: grid.positions[start.halfQuadratureIndex]?.timeSeconds ?? 0,
      endTimeSeconds: grid.positions[end.halfQuadratureIndex]?.timeSeconds ?? 0,
      label: start.label,
    })
  }
  return sections
}

export interface ValidationError {
  code: 'duplicate' | 'out_of_range' | 'invalid_duration' | 'not_increasing'
  message: string
  boundaryId?: string
}

/** Validates the FULL boundary set against docs/SECTION_GROUND_TRUTH_V1.md
 * §4. Only checks the annotated range (between first and last boundary) -
 * lead-in/tail are never validated, per the resolved partial-ground-truth
 * policy. Called both client-side (before enabling Save) and mirrored
 * server-side (defense in depth). */
export function validateBoundaries(boundaries: GroundTruthBoundary[], grid: HalfQuadratureGrid): ValidationError[] {
  const errors: ValidationError[] = []
  const sorted = sortedBoundaries(boundaries)

  const seen = new Set<number>()
  for (const b of sorted) {
    if (seen.has(b.halfQuadratureIndex)) {
      errors.push({ code: 'duplicate', message: `Límite repetido en ${halfQuadratureIndexToLabel(b.halfQuadratureIndex)}`, boundaryId: b.id })
    }
    seen.add(b.halfQuadratureIndex)
    if (b.halfQuadratureIndex < 0 || b.halfQuadratureIndex >= grid.positions.length) {
      errors.push({ code: 'out_of_range', message: `El límite en la posición ${b.halfQuadratureIndex} está fuera de la grilla de este tema (0..${grid.positions.length - 1})`, boundaryId: b.id })
    }
  }

  for (let i = 0; i < sorted.length - 1; i++) {
    const cur = sorted[i]
    const nxt = sorted[i + 1]
    if (!cur || !nxt) continue
    const steps = nxt.halfQuadratureIndex - cur.halfQuadratureIndex
    if (steps <= 0) {
      errors.push({ code: 'not_increasing', message: `Los límites tienen que ir en orden (${halfQuadratureIndexToLabel(cur.halfQuadratureIndex)} -> ${halfQuadratureIndexToLabel(nxt.halfQuadratureIndex)})` })
      continue
    }
    const validDuration = steps === 1 || steps % 2 === 0
    if (!validDuration) {
      const quadratures = steps / 2
      errors.push({
        code: 'invalid_duration',
        message: `La sección ${halfQuadratureIndexToLabel(cur.halfQuadratureIndex)} -> ${halfQuadratureIndexToLabel(nxt.halfQuadratureIndex)} quedaría de ${quadratures}Q y no se permite (solo 0.5Q o cuadraturas enteras)`,
        boundaryId: nxt.id,
      })
    }
  }

  return errors
}

export function canAddBoundary(boundaries: GroundTruthBoundary[], halfQuadratureIndex: number): boolean {
  return !boundaries.some((b) => b.halfQuadratureIndex === halfQuadratureIndex)
}
