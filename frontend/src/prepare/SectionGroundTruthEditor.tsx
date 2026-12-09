// SECTION GROUND TRUTH EDITOR - manual annotation tool for
// docs/SECTION_GROUND_TRUTH_V1.md, scoped to New Official Library tracks.
// Functional UI only (per the request: "no necesito diseño final") - not
// Game 4, not a Mix Trainer game, and not wired into MixTrainerApp.tsx.
// Games 1/2/3 and every shared CDJ component are imported unmodified;
// nothing here edits them.
import { artistLabel } from '../app/trackLabel'
import { useEffect, useState } from 'react'
import { Plus, Trash2, Move, Save } from 'lucide-react'
import { colors, inputStyle, buttonPrimary, buttonDisabled, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import CDJScreen from '../dj-ui/CDJScreen'
import { createMockWaveformSource } from '../dj-ui/waveformSource'
import type { DeckState } from '../dj-ui/mockData'
import type { Marker } from '../dj-ui/markers'
import { loadHalfQuadratureGrid, type HalfQuadratureGrid } from '../data/halfQuadratureGridData'
import { findNearestHalfQuadraturePosition } from '../mix-trainer/games/game3/freePivotEnergyEngine'
import {
  deriveSections,
  validateBoundaries,
  canAddBoundary,
  halfQuadratureIndexToLabel,
  CURRENT_VERSION,
  type GroundTruthBoundary,
  type SectionGroundTruth,
} from './sectionGroundTruth'
import { apiFetchJson, apiGet } from '../api/client'
import { PrepareStatusSchema, SectionGroundTruthGetSchema, SectionGroundTruthSaveSchema, SyncResultSchema } from '../api/phaSchemas'
interface Props {
  /** Resolved by the caller (e.g. via GET /api/tracks/by-path for a ReviewEntry's path) - null means "not
   * registered in the Track Registry yet", same message as before. */
  registryTrackId: string | null
  title: string
  artist: string
  onClose: () => void
}

function newId(): string {
  return Math.random().toString(36).slice(2, 10)
}

export default function SectionGroundTruthEditor({ registryTrackId, title, artist, onClose }: Props) {
  // Canonical identity is registryTrackId (docs/TRACK_REGISTRY_V1_DESIGN.md
  // section 4/7 R3): resolve it to the real analysisTrackId via the
  // backend FIRST, never build data/new_library_analysis/<id>/ paths from
  // anything else. A track with no registryTrackId yet (not registered -
  // R4/Bandcamp integration territory, not this turn) or one registered
  // but never analyzed (test case 8: analysis.trackId still null) gets a
  // clear message here instead of a silent, wrong-path 404.
  const [analysisTrackId, setAnalysisTrackId] = useState<string | null>(null)
  const [grid, setGrid] = useState<HalfQuadratureGrid | null>(null)
  const [boundaries, setBoundaries] = useState<GroundTruthBoundary[]>([])
  const [pendingIndex, setPendingIndex] = useState<number | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [syncWarning, setSyncWarning] = useState<string | null>(null)
  const [existingMeta, setExistingMeta] = useState<{ version: number; annotatedAt: string } | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      setLoading(true)
      setLoadError(null)

      if (!registryTrackId) {
        setLoadError('This track is not yet registered in the Track Registry — Ground Truth editing requires Analyze + Registry registration first (see docs/TRACK_REGISTRY_V1_DESIGN.md).')
        setLoading(false)
        return
      }

      const prepareRes = await apiFetchJson(`/api/tracks/${encodeURIComponent(registryTrackId)}/prepare`)
      if (cancelled) return
      if (prepareRes.status === 404) {
        setLoadError(`Registry entry ${registryTrackId} not found (it may have been removed).`)
        setLoading(false)
        return
      }
      const prepare = PrepareStatusSchema.parse(prepareRes.json)
      if (cancelled) return
      if (!prepare.ready || !prepare.analysisTrackId) {
        setLoadError('This track is registered but has not completed Analyze yet — no analysisTrackId to resolve artifacts from.')
        setLoading(false)
        return
      }
      const resolvedAnalysisTrackId = prepare.analysisTrackId
      setAnalysisTrackId(resolvedAnalysisTrackId)

      const [gridData, gtRes] = await Promise.all([
        loadHalfQuadratureGrid(resolvedAnalysisTrackId),
        apiGet(`/api/pha-analysis/section-ground-truth?trackId=${encodeURIComponent(resolvedAnalysisTrackId)}`, SectionGroundTruthGetSchema),
      ])
      if (cancelled) return
      if (!gridData) {
        setLoadError('No half-quadrature grid available for this track yet (run Analyze first).')
        setLoading(false)
        return
      }
      setGrid(gridData)
      if (gtRes.exists && gtRes.groundTruth) {
        const gt: SectionGroundTruth = gtRes.groundTruth
        setBoundaries(gt.boundaries)
        setExistingMeta({ version: gt.version, annotatedAt: gt.annotatedAt })
      }
      setLoading(false)
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [registryTrackId])

  if (loading) return <div style={{ color: colors.textDim, fontSize: 13 }}>Loading half-quadrature grid…</div>
  if (loadError || !grid || !analysisTrackId) return <div style={{ color: colors.danger, fontSize: 13 }}>{loadError}</div>

  const sections = deriveSections(boundaries, grid)
  const errors = validateBoundaries(boundaries, grid)
  const sortedBoundaries = [...boundaries].sort((a, b) => a.halfQuadratureIndex - b.halfQuadratureIndex)
  const selected = sortedBoundaries.find((b) => b.id === selectedId) ?? null

  const deck: DeckState = {
    trackIndex: 0,
    trackName: title,
    artist,
    bpm: 0,
    key: '',
    durationSeconds: grid.positions[grid.positions.length - 1]?.timeSeconds ?? 0,
    currentTime: 0,
    playing: false,
    skin: 'threeBand',
    waveform: createMockWaveformSource(1, grid.positions[grid.positions.length - 1]?.timeSeconds ?? 60, 122),
    beatTimes: grid.positions.map((p) => p.timeSeconds),
    phraseSegments: [],
    real: null,
  }

  const markers: Marker[] = [
    ...sortedBoundaries.map(
      (b): Marker => ({
        timeSeconds: grid.positions[b.halfQuadratureIndex]?.timeSeconds ?? 0,
        label: halfQuadratureIndexToLabel(b.halfQuadratureIndex),
        color: b.id === selectedId ? '#ff36e0' : '#22ff66',
        style: 'dashed',
        glow: b.id === selectedId ? 10 : 5,
      }),
    ),
    ...(pendingIndex != null
      ? [
          {
            timeSeconds: grid.positions[pendingIndex]?.timeSeconds ?? 0,
            label: 'PENDING',
            color: '#ffffff',
            style: 'solid' as const,
          },
        ]
      : []),
  ]

  function handlePointer(fracX: number) {
    if (!grid) return
    const rawTime = fracX * deck.durationSeconds
    const nearest = findNearestHalfQuadraturePosition(grid, rawTime)
    if (nearest) setPendingIndex(nearest.beatIndex / 16)
  }

  function handleAdd() {
    if (pendingIndex == null) return
    if (!canAddBoundary(boundaries, pendingIndex)) return
    setBoundaries((prev) => [...prev, { id: newId(), halfQuadratureIndex: pendingIndex }])
    setSaved(false)
  }

  function handleDelete() {
    if (!selected) return
    setBoundaries((prev) => prev.filter((b) => b.id !== selected.id))
    setSelectedId(null)
    setSaved(false)
  }

  function handleMove() {
    if (!selected || pendingIndex == null) return
    if (pendingIndex === selected.halfQuadratureIndex) return
    if (!canAddBoundary(boundaries.filter((b) => b.id !== selected.id), pendingIndex)) return
    setBoundaries((prev) => prev.map((b) => (b.id === selected.id ? { ...b, halfQuadratureIndex: pendingIndex } : b)))
    setSaved(false)
  }

  async function handleSave() {
    if (errors.length > 0 || !grid || !analysisTrackId) return
    setSaving(true)
    setSaveError(null)
    setSyncWarning(null)
    try {
      const payload: SectionGroundTruth = {
        trackId: analysisTrackId, // section_ground_truth.json's own trackId field stays the analysis alias, never registryTrackId
        version: (existingMeta?.version ?? 0) + 1,
        gridSnapshot: { beatsPerStep: grid.beatsPerStep, positionCount: grid.positions.length },
        boundaries,
        annotatedAt: new Date().toISOString(),
      }
      const res = await apiFetchJson('/api/pha-analysis/section-ground-truth', { method: 'POST', body: payload })
      const body = SectionGroundTruthSaveSchema.parse(res.json ?? {})
      if (!res.ok) throw new Error(body.error || `save failed (${res.status})`)
      setExistingMeta({ version: payload.version, annotatedAt: payload.annotatedAt })
      setSaved(true)

      // GT itself is already saved and is the source of truth at this
      // point - a failure past this line only means the Registry's own
      // cached groundTruth.status/boundaryCount index is stale until the
      // next sync, never that the save failed. Never revert/retry the GT
      // write because of this.
      if (registryTrackId) {
        try {
          const syncRes = await apiFetchJson(`/api/tracks/${encodeURIComponent(registryTrackId)}/ground-truth-sync`, { method: 'POST' })
          if (!syncRes.ok) {
            const syncBody = SyncResultSchema.safeParse(syncRes.json)
            throw new Error((syncBody.success ? syncBody.data.error : null) || `registry sync failed (${syncRes.status})`)
          }
        } catch (syncErr) {
          setSyncWarning(
            `Ground Truth saved successfully, but the Track Registry's cached status could not be refreshed (${syncErr instanceof Error ? syncErr.message : String(syncErr)}). Reopen this editor to retry the refresh.`,
          )
        }
      }
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : String(err))
    } finally {
      setSaving(false)
    }
  }

  const canAdd = pendingIndex != null && canAddBoundary(boundaries, pendingIndex)
  const canMove = !!selected && pendingIndex != null && pendingIndex !== selected.halfQuadratureIndex
  const canSave = errors.length === 0 && !saving

  return (
    <div style={pageContentStyle}>
      <SectionHeader title="Section Ground Truth Editor" subtitle={`${title} — ${artistLabel(artist)} · half-quadrature (0.5Q) resolution`} />
      <button onClick={onClose} style={{ ...buttonPrimary, background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, marginBottom: 16 }}>
        ← Back to Prepare
      </button>

      <div style={{ marginBottom: 16, maxWidth: 900 }}>
        <CDJScreen deck={deck} mode="threeBand" isMaster minimal markers={markers} onOverviewPointer={(fracX, phase) => (phase === 'down' || phase === 'move') && handlePointer(fracX)} />
      </div>

      <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 14 }}>
        Click the waveform to snap to the nearest half-quadrature position (white PENDING marker), then ADD, or select an existing boundary below and MOVE it to the pending position.
        {pendingIndex != null && (
          <span style={{ color: colors.text }}> Pending: {halfQuadratureIndexToLabel(pendingIndex)}.</span>
        )}
      </div>

      <div style={{ display: 'flex', gap: 8, marginBottom: 18, flexWrap: 'wrap' }}>
        <button onClick={handleAdd} disabled={!canAdd} style={{ ...(canAdd ? buttonPrimary : buttonDisabled), display: 'flex', alignItems: 'center', gap: 6 }}>
          <Plus size={13} /> Add Section Boundary
        </button>
        <button onClick={handleDelete} disabled={!selected} style={{ ...(selected ? buttonPrimary : buttonDisabled), background: selected ? colors.dangerSolid : undefined, display: 'flex', alignItems: 'center', gap: 6 }}>
          <Trash2 size={13} /> Delete Selected
        </button>
        <button onClick={handleMove} disabled={!canMove} style={{ ...(canMove ? buttonPrimary : buttonDisabled), display: 'flex', alignItems: 'center', gap: 6 }}>
          <Move size={13} /> Move Selected to Pending
        </button>
        <button onClick={handleSave} disabled={!canSave} style={{ ...(canSave ? buttonPrimary : buttonDisabled), background: canSave ? colors.goodSolid : undefined, display: 'flex', alignItems: 'center', gap: 6 }}>
          <Save size={13} /> {saving ? 'Saving…' : 'Save'}
        </button>
      </div>

      {errors.length > 0 && (
        <div style={{ marginBottom: 14, fontSize: 11.5, color: colors.danger }}>
          {errors.map((e, i) => (
            <div key={i}>⚠ {e.message}</div>
          ))}
        </div>
      )}
      {saveError && <div style={{ fontSize: 11.5, color: colors.danger, marginBottom: 14 }}>{saveError}</div>}
      {saved && !saveError && <div style={{ fontSize: 11.5, color: colors.good, marginBottom: 14 }}>Saved (version {existingMeta?.version}).</div>}
      {syncWarning && <div style={{ fontSize: 11.5, color: colors.warn, marginBottom: 14 }}>⚠ {syncWarning}</div>}

      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
        <div style={{ flex: '1 1 320px' }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: colors.textFaint, textTransform: 'uppercase', letterSpacing: 0.4, marginBottom: 8 }}>Boundaries ({sortedBoundaries.length})</div>
          {sortedBoundaries.length === 0 && <div style={{ color: colors.textFaint, fontSize: 12 }}>No boundaries yet.</div>}
          {sortedBoundaries.map((b) => (
            <div
              key={b.id}
              onClick={() => setSelectedId(b.id === selectedId ? null : b.id)}
              style={{
                padding: '8px 10px',
                marginBottom: 6,
                borderRadius: 6,
                cursor: 'pointer',
                background: b.id === selectedId ? 'rgba(255,54,224,0.12)' : colors.card,
                border: `1px solid ${b.id === selectedId ? '#ff36e0' : colors.cardBorder}`,
                fontSize: 12.5,
              }}
            >
              {halfQuadratureIndexToLabel(b.halfQuadratureIndex)}
              {b.label && <span style={{ color: colors.textDim }}> — {b.label}</span>}
            </div>
          ))}
        </div>

        <div style={{ flex: '1 1 320px' }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: colors.textFaint, textTransform: 'uppercase', letterSpacing: 0.4, marginBottom: 8 }}>
            Derived Sections ({sections.length})
          </div>
          {sortedBoundaries.length < 2 && <div style={{ color: colors.textFaint, fontSize: 12 }}>Need at least 2 boundaries to derive a section.</div>}
          {sections.map((s) => (
            <div key={s.id} style={{ padding: '8px 10px', marginBottom: 6, borderRadius: 8, background: colors.card, border: `1px solid ${colors.cardBorder}`, fontSize: 12.5 }}>
              <strong>SECTION {s.index}</strong> — {s.startLabel} → {s.endLabel} — {s.durationQuadratures}Q
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
