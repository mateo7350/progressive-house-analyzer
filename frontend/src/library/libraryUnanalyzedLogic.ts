// Pure logic for Library's "sin analizar todavía" rows (2026-10-07): a Discover import whose status is
// 'imported'/'sent_pending_analysis' but whose path has no review.entries match at all (PHA never ran its own
// analysis pipeline on it, so it has no cues/decision/write-mark - see LibraryView.tsx's own header comment on
// why review.entries excludes it). Extracted here, separate from LibraryView.tsx's JSX, purely so this can be
// unit-tested without rendering a component - same convention as reviewLogic.ts/discoverViewLogic.ts.
import { T } from '../texts'
export interface UnanalyzedImportInfo {
  registryTrackId: string
  audioPath: string
  rekordboxStatus: string | null
  /** 2026-10-14 (Secret Love/Joggen bug): true once "Olvidar track" ran for this track (see
   * trackRegistryStore.ts's listTrackSummaries). A forgotten track has no review.entries row ON PURPOSE - without
   * this it looked exactly like "never analyzed", resurrecting it as a ghost "Falta análisis de PHA" row. */
  isForgotten?: boolean
}

/** `registry_<id>`, never just the bare registryTrackId - keeps a virtual row's key distinct from any real
 * review.entries key, and still passes the devserver's SAFE_KEY validation (no ':' allowed there). */
export function registryKey(registryTrackId: string): string {
  return `registry_${registryTrackId}`
}

/** Every Registry track summary with a discover_classification at all (rekordboxStatus is 'imported',
 * 'sent_pending_analysis' or 'analyzed') whose normalized audioPath isn't in `analyzedPaths` (the paths
 * review.entries already covers) - PHA's OWN analysis pipeline never ran on it regardless of where it stands with
 * Rekordbox (2026-10-07: Joggen's case - already 'analyzed' by Rekordbox, but still has no review.entries row at
 * all, so it was invisible everywhere in Library until this included 'analyzed' too). "Enviar a Rekordbox" only
 * ever applies to 'imported' - see resolveEligibleRegistryIds below, which is the one place that distinction
 * still matters. */
export function unanalyzedImportsFrom<T extends UnanalyzedImportInfo>(trackSummaries: T[], analyzedPaths: Set<string>, normalizePath: (p: string) => string): T[] {
  return trackSummaries.filter(
    (t) =>
      !t.isForgotten &&
      (t.rekordboxStatus === 'imported' || t.rekordboxStatus === 'sent_pending_analysis' || t.rekordboxStatus === 'analyzed') &&
      !analyzedPaths.has(normalizePath(t.audioPath)),
  )
}

/** The same as unanalyzedImportsFrom, gated on review.entries actually being loaded (2026-10-07, real bug
 * confirmed on screen - not just reasoned about: with review.loading still true, review.entries is still [],
 * so `analyzedPaths` would be empty and EVERY classified registry entry looked like a virtual "sin analizar"
 * row - 209 of 209 real tracks, every one wrongly claimed unanalyzed, for as long as review-list's own fetch
 * took (measured 2-10+ seconds on a cold worker, never just a one-frame flash). While `reviewLoading` is true,
 * returns [] unconditionally - no virtual row of any kind until there is a real, complete set to compare
 * against. */
export function unanalyzedImportsWhileReady<T extends UnanalyzedImportInfo>(
  trackSummaries: T[],
  analyzedPaths: Set<string>,
  normalizePath: (p: string) => string,
  reviewLoading: boolean,
): T[] {
  return reviewLoading ? [] : unanalyzedImportsFrom(trackSummaries, analyzedPaths, normalizePath)
}

/** Cues-column legend for a "sin analizar todavía" row, by rekordboxStatus (2026-10-07: distinct wording per
 * status - a track that was never sent reads very differently from one that's already in Rekordbox waiting on
 * its own analysis, which reads differently again from one Rekordbox already analyzed but PHA hasn't touched). */
const UNANALYZED_LEGEND: Record<string, string> = {
  imported: T.library.libraryUnanalyzedLogic.noEnviadoARekordbox,
  sent_pending_analysis: T.library.libraryUnanalyzedLogic.esperandoAnalisisDeRekordbox,
  analyzed: T.library.libraryUnanalyzedLogic.faltaAnalisisDePha,
}

export function unanalyzedLegend(rekordboxStatus: string | null): string {
  return (rekordboxStatus && UNANALYZED_LEGEND[rekordboxStatus]) || T.library.libraryUnanalyzedLogic.sinAnalizar
}

/** The "Enviar a Rekordbox" selection resolver: a selected key is EITHER a real review.entries key (resolved via
 * `resolveReal`, unchanged from before this feature) OR one of the virtual `registryKey(...)` keys from
 * `unanalyzedImports` (resolved directly by registryTrackId, never through review.entries at all - that track
 * deliberately has no entry there). Only 'imported' status is eligible either way - 'sent_pending_analysis' can
 * show as a virtual row (so it stays visible) but is never re-sendable. */
export function resolveEligibleRegistryIds<T extends UnanalyzedImportInfo>(
  selectedKeys: Iterable<string>,
  resolveReal: (key: string) => string | null,
  unanalyzedImports: T[],
): string[] {
  const byKey = new Map(unanalyzedImports.map((t) => [registryKey(t.registryTrackId), t]))
  const ids: string[] = []
  for (const key of selectedKeys) {
    const realId = resolveReal(key)
    if (realId) {
      ids.push(realId)
      continue
    }
    const unanalyzed = byKey.get(key)
    if (unanalyzed && unanalyzed.rekordboxStatus === 'imported') ids.push(unanalyzed.registryTrackId)
  }
  return ids
}

/** The imports that are in no playlist: no destination chosen, and not put in one inside Rekordbox either. */
export function withoutPlaylist<T extends UnanalyzedImportInfo & { playlistName: string | null }>(imports: T[], inPlaylists: Set<string>, normalizePath: (p: string) => string): T[] {
  return imports.filter((t) => !t.playlistName && !inPlaylists.has(normalizePath(t.audioPath)))
}
