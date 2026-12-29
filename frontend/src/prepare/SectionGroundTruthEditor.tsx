// SECTION GROUND TRUTH EDITOR - manual annotation tool for
// docs/SECTION_GROUND_TRUTH_V1.md, scoped to New Official Library tracks.
// Functional UI only (per the request: "no necesito diseño final") - not
// Game 4, not a Mix Trainer game, and not wired into MixTrainerApp.tsx.
// Games 1/2/3 and every shared CDJ component are imported unmodified;
// nothing here edits them.
import { artistLabel } from '../app/trackLabel'
import { useEffect, useState } from 'react'
import { ArrowLeft, Move, Plus, Save, Trash2, TriangleAlert } from '../app/ui/icons'
import { colors, pageContentStyle, waveMarker } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import CDJOverview from '../dj-ui/CDJOverview'
import { OverviewMarks } from '../dj-ui/MarkStrip'
import { MARK_STRIP_HEIGHT } from '../dj-ui/markStripHeight'
import CueLegend, { cueHex } from '../mix-trainer/shared/CueLegend'
import { loadRealTrackWaveform, type RealTrackWaveform } from '../data/realWaveformData'
import { loadMemoryCueProjection, type MemoryCueProjection } from '../mix-trainer/games/game4/memoryCues'
import type { Marker } from '../dj-ui/markers'
import { loadHalfQuadratureGrid, type HalfQuadratureGrid } from '../data/halfQuadratureGridData'
import { findNearestHalfQuadraturePosition } from '../mix-trainer/games/game3/freePivotEnergyEngine'
import { deriveSections, validateBoundaries, canAddBoundary, halfQuadratureIndexToLabel, type GroundTruthBoundary, type SectionGroundTruth } from './sectionGroundTruth'
import { apiFetchJson, apiGet } from '../api/client'
import { PrepareStatusSchema, SectionGroundTruthGetSchema, SectionGroundTruthSaveSchema, SyncResultSchema } from '../api/phaSchemas'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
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
  const [real, setReal] = useState<RealTrackWaveform | null>(null)
  const [cues, setCues] = useState<MemoryCueProjection | null>(null)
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
        setLoadError(T.prepare.sectionGroundTruthEditor.esteTemaTodaviaNoEsta)
        setLoading(false)
        return
      }

      const prepareRes = await apiFetchJson(`/api/tracks/${encodeURIComponent(registryTrackId)}/prepare`)
      if (cancelled) return
      if (prepareRes.status === 404) {
        setLoadError(T.prepare.sectionGroundTruthEditor.noSeEncontroElTema)
        setLoading(false)
        return
      }
      const prepare = PrepareStatusSchema.parse(prepareRes.json)
      if (cancelled) return
      if (!prepare.ready || !prepare.analysisTrackId) {
        setLoadError(T.prepare.sectionGroundTruthEditor.esteTemaEstaRegistradoPero)
        setLoading(false)
        return
      }
      const resolvedAnalysisTrackId = prepare.analysisTrackId
      setAnalysisTrackId(resolvedAnalysisTrackId)

      const [gridData, waveform, plan, gtRes] = await Promise.all([
        loadHalfQuadratureGrid(resolvedAnalysisTrackId),
        loadRealTrackWaveform(resolvedAnalysisTrackId),
        loadMemoryCueProjection(resolvedAnalysisTrackId),
        apiGet(`/api/pha-analysis/section-ground-truth?trackId=${encodeURIComponent(resolvedAnalysisTrackId)}`, SectionGroundTruthGetSchema),
      ])
      if (cancelled) return
      if (!gridData) {
        setLoadError(T.prepare.sectionGroundTruthEditor.esteTemaTodaviaNoTiene)
        setLoading(false)
        return
      }
      if (!waveform) {
        setLoadError(T.prepare.sectionGroundTruthEditor.esteTemaNoTieneLa)
        setLoading(false)
        return
      }
      setGrid(gridData)
      setReal(waveform)
      setCues(plan)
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

  if (loading) return <div style={{ color: colors.textDim, fontSize: 13 }}>{T.prepare.sectionGroundTruthEditor.cargandoLaGrilla}</div>
  if (loadError || !grid || !real || !analysisTrackId) return <Notice kind="error" style={{ fontSize: 13 }}>{loadError}</Notice>

  const sections = deriveSections(boundaries, grid)
  const errors = validateBoundaries(boundaries, grid)
  const sortedBoundaries = [...boundaries].sort((a, b) => a.halfQuadratureIndex - b.halfQuadratureIndex)
  const selected = sortedBoundaries.find((b) => b.id === selectedId) ?? null

  const duration = real.meta.durationSeconds

  const markers: Marker[] = [
    ...(cues?.cues ?? []).map((c): Marker => ({ timeSeconds: c.startSeconds, label: T.prepare.sectionGroundTruthEditor.cueQ(c.quadrature), color: cueHex(c.color), shape: 'cue' })),
    ...sortedBoundaries.map(
      (b, i): Marker => ({
        timeSeconds: grid.positions[b.halfQuadratureIndex]?.timeSeconds ?? 0,
        label: halfQuadratureIndexToLabel(b.halfQuadratureIndex),
        color: b.id === selectedId ? waveMarker.ideal : waveMarker.pivot,
        shape: 'section',
        letter: String(i + 1), // these sections have no pad: numbered as in the list below
        selected: b.id === selectedId,
      }),
    ),
    ...(pendingIndex != null
      ? [
          {
            timeSeconds: grid.positions[pendingIndex]?.timeSeconds ?? 0,
            label: T.prepare.sectionGroundTruthEditor.pendiente2,
            color: waveMarker.position,
            style: 'solid' as const,
          },
        ]
      : []),
  ]

  function handlePointer(fracX: number) {
    if (!grid) return
    const rawTime = fracX * duration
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
      if (!res.ok) throw new Error(body.error || T.prepare.sectionGroundTruthEditor.noSePudoGuardar(res.status))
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
            throw new Error((syncBody.success ? syncBody.data.error : null) || T.prepare.sectionGroundTruthEditor.noSePudoActualizarEl(syncRes.status))
          }
        } catch (syncErr) {
          setSyncWarning(
            T.prepare.sectionGroundTruthEditor.lasSeccionesSeGuardaronPero(syncErr instanceof Error ? syncErr.message : String(syncErr)),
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
      <SectionHeader title={T.prepare.sectionGroundTruthEditor.seccionesParaPlanificarUnaMezcla} subtitle={T.prepare.sectionGroundTruthEditor.deAMediaCuadratura0(title, artistLabel(artist))} />
      <Button onClick={onClose} style={{ marginBottom: 16 }}>
        <ArrowLeft style={{ verticalAlign: -3, marginRight: 6 }} />{T.prepare.sectionGroundTruthEditor.volverABiblioteca}
      </Button>

      <div style={{ marginBottom: 16, maxWidth: 900 }}>
        <div data-section-waveform style={{ background: waveMarker.black, borderRadius: 6, padding: 8, height: 120 + MARK_STRIP_HEIGHT.withSections }}>
          <OverviewMarks markers={markers} sections durationSeconds={duration} onPointer={(fracX, phase) => (phase === 'down' || phase === 'move') && handlePointer(fracX)} />
          <div style={{ height: 120 }}>
          <CDJOverview
            source={{ durationSeconds: duration, resolutionPerSecond: 0, sample: () => 0 }} // never sampled: `real` is drawn
            real={real}
            currentTimeSeconds={0}
            mode="threeBand"
            pxPerSecond={55}
            playheadRatio={0.27}
            minimal
            markers={markers}
            onOverviewPointer={(fracX, phase) => (phase === 'down' || phase === 'move') && handlePointer(fracX)}
          />
          </div>
        </div>
        {cues && <CueLegend />}
      </div>

      <div style={{ fontSize: 11, color: colors.textFaint, marginBottom: 14 }}>
        {T.prepare.sectionGroundTruthEditor.haceClicEnLaForma}
        {pendingIndex != null && (
          <span style={{ color: colors.text }}>{T.prepare.sectionGroundTruthEditor.pendiente}<b data-pending>{halfQuadratureIndexToLabel(pendingIndex)}</b>.</span>
        )}
      </div>

      <div style={{ display: 'flex', gap: 8, marginBottom: 18, flexWrap: 'wrap' }}>
        <Button onClick={handleAdd} disabled={!canAdd} kind="primary" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <Plus />{T.prepare.sectionGroundTruthEditor.agregarLimite}
        </Button>
        <Button onClick={handleDelete} disabled={!selected} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <Trash2 />{T.prepare.sectionGroundTruthEditor.borrarElElegido}
        </Button>
        <Button onClick={handleMove} disabled={!canMove} kind="primary" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <Move />{T.prepare.sectionGroundTruthEditor.moverElElegidoALa}
        </Button>
        <Button onClick={handleSave} disabled={!canSave} kind="primary" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <Save /> {saving ? T.prepare.sectionGroundTruthEditor.guardando : T.prepare.sectionGroundTruthEditor.guardar}
        </Button>
      </div>

      {errors.length > 0 && (
        <div style={{ marginBottom: 14, fontSize: 11.5 }}>
          {errors.map((e, i) => (
            <div key={i}><TriangleAlert style={{ verticalAlign: -3, marginRight: 6 }} />{e.message}</div>
          ))}
        </div>
      )}
      {saveError && <Notice kind="error" style={{ fontSize: 11.5, marginBottom: 14 }}>{saveError}</Notice>}
      {saved && !saveError && <Notice kind="ok" style={{ fontSize: 11.5, marginBottom: 14 }}>{T.prepare.sectionGroundTruthEditor.guardadoVersion(existingMeta?.version)}</Notice>}
      {syncWarning && <Notice kind="warn" style={{ fontSize: 11.5, marginBottom: 14 }}>{syncWarning}</Notice>}

      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
        <div style={{ flex: '1 1 320px' }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: colors.textFaint, textTransform: 'uppercase', letterSpacing: 0.4, marginBottom: 8 }}>{T.prepare.sectionGroundTruthEditor.limites(sortedBoundaries.length)}</div>
          {sortedBoundaries.length === 0 && <div style={{ color: colors.textFaint, fontSize: 12 }}>{T.prepare.sectionGroundTruthEditor.todaviaNoHayLimites}</div>}
          {sortedBoundaries.map((b) => (
            <div
              key={b.id}
              onClick={() => setSelectedId(b.id === selectedId ? null : b.id)}
              style={{
                padding: '8px 10px',
                marginBottom: 6,
                borderRadius: 6,
                cursor: 'pointer',
                background: b.id === selectedId ? colors.selected : colors.card,
                border: `1px solid ${b.id === selectedId ? colors.text : colors.cardBorder}`,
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
            {T.prepare.sectionGroundTruthEditor.seccionesResultantes(sections.length)}
          </div>
          {sortedBoundaries.length < 2 && <div style={{ color: colors.textFaint, fontSize: 12 }}>{T.prepare.sectionGroundTruthEditor.hacenFaltaAlMenos2}</div>}
          {sections.map((s) => (
            <div key={s.id} style={{ padding: '8px 10px', marginBottom: 6, borderRadius: 8, background: colors.card, border: `1px solid ${colors.cardBorder}`, fontSize: 12.5 }}>
              <strong>{T.prepare.sectionGroundTruthEditor.seccion(s.index)}</strong> — {s.startLabel} → {s.endLabel} — {s.durationQuadratures}{T.prepare.sectionGroundTruthEditor.q}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
