// «Sacar tema», from Preparar and Biblioteca. It shows what will happen to each track, asks whether it also leaves
// Rekordbox (default no) and needs a checkbox before doing anything. The decisions are in removeTrackLogic.ts.
import { useEffect, useState } from 'react'
import { AlertTriangle } from 'lucide-react'
import { colors, buttonPrimary, buttonDisabled, buttonSmall } from '../app/theme'
import { apiFetchJson, apiGet } from '../api/client'
import { RemovePreviewResponseSchema, RemoveResultSchema, TrackListSchema } from '../api/phaSchemas'
import { SkeletonLine } from '../app/LoadingSkeleton'
import { reviewApi } from './reviewApi'
import { deleteConsequences, normalizePath } from './reviewLogic'
import {
  DEFAULT_REMOVE_DIALOG_STATE, canConfirmRemove, classify, outcomeText, planRemoval, rekordboxDeletions, removeConfirmPhrase,
  type RegistryFacts, type RemoveRow, type RemoveTarget,
} from './removeTrackLogic'
import { T } from '../texts'

/** A selected track as the screens know it: `path` finds its registry entry when the screen does not have the id. */
export type RemoveSelection = RemoveTarget & { path?: string }

async function loadRows(selection: RemoveSelection[]): Promise<{ rows: RemoveRow[]; rekordboxOpen: boolean }> {
  const needsId = selection.some((t) => !t.registryTrackId && t.path)
  const summaries = needsId ? (await apiGet('/api/tracks', TrackListSchema)).tracks : []
  const idByPath = new Map(summaries.map((t) => [normalizePath(t.audioPath), t.registryTrackId]))
  const targets = selection.map((t) => ({ ...t, registryTrackId: t.registryTrackId ?? (t.path ? idByPath.get(normalizePath(t.path)) : undefined) }))

  const keys = targets.flatMap((t) => (t.key ? [t.key] : []))
  let rekordboxOpen = false
  let deleteRows = new Map<string, Parameters<typeof classify>[1]>()
  if (keys.length > 0) {
    const res = await reviewApi.deletePreviewBatch(keys)
    if (!res.ok) throw new Error(res.message)
    rekordboxOpen = res.data.rekordboxOpen
    deleteRows = new Map(res.data.tracks.map((r) => [r.key, r]))
  }
  const rows = await Promise.all(targets.map(async (t) => {
    let registry: RegistryFacts | undefined
    if (t.registryTrackId) {
      const res = await apiFetchJson(`/api/tracks/${encodeURIComponent(t.registryTrackId)}/remove-preview`)
      const body = RemovePreviewResponseSchema.parse(res.json ?? {})
      registry = { ok: res.ok && body.ok !== false, stillInRekordbox: body.stillInRekordbox, message: body.message ?? undefined }
    }
    return classify(t, t.key ? deleteRows.get(t.key) : undefined, registry)
  }))
  return { rows, rekordboxOpen }
}

/** Runs the plan. Returns the ids that left and one line per track that did not. */
async function removeRows(rows: RemoveRow[], alsoRekordbox: boolean): Promise<{ done: string[]; failures: string[] }> {
  const plan = planRemoval(rows, alsoRekordbox)
  const failed = new Map<string, string>()
  const fail = (key: string, message: string) => failed.set(rows.find((r) => r.target.key === key)?.target.id ?? key, message)
  const batch = async (keys: string[], call: () => ReturnType<typeof reviewApi.forgetBatch> | ReturnType<typeof reviewApi.deleteBatch>) => {
    if (keys.length === 0) return
    const res = await call()
    if (!res.ok) keys.forEach((k) => fail(k, res.message))
    else for (const r of res.data.tracks) if (!r.ok) fail(r.key, r.message ?? r.error)
  }
  await batch(plan.deleteKeys, () => reviewApi.deleteBatch(plan.deleteKeys))
  await batch(plan.hideKeys, () => reviewApi.forgetBatch(plan.hideKeys, true))
  await batch(plan.forgetKeys, () => reviewApi.forgetBatch(plan.forgetKeys))
  for (const { registryTrackId, target } of plan.registry) {
    if (failed.has(target.id)) continue // it stayed in the list: its files and data stay too
    const res = await apiFetchJson(`/api/tracks/${encodeURIComponent(registryTrackId)}/remove`, { method: 'POST', body: { confirm: true } })
    const body = RemoveResultSchema.parse(res.json ?? {})
    if (!res.ok || body.ok === false) failed.set(target.id, body.message ?? T.prepare.removeTrackDialog.noSePudoSacar)
  }
  const attempted = rows.filter((r) => !r.blocked)
  return {
    done: attempted.filter((r) => !failed.has(r.target.id)).map((r) => r.target.id),
    failures: attempted.flatMap((r) => (failed.has(r.target.id) ? [`${r.target.label}: ${failed.get(r.target.id)}`] : [])),
  }
}

export default function RemoveTrackDialog({ selection, onClose, onDone }: {
  selection: RemoveSelection[]
  onClose: () => void
  /** The ids (RemoveTarget.id) that are gone. */
  onDone: (ids: string[]) => void
}) {
  const [rows, setRows] = useState<RemoveRow[] | null>(null)
  const [rekordboxOpen, setRekordboxOpen] = useState(false)
  const [state, setState] = useState(DEFAULT_REMOVE_DIALOG_STATE)
  const [removing, setRemoving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [failures, setFailures] = useState<string[] | null>(null)
  // the selection is what was chosen when the dialog opened
  const [targets] = useState(selection)

  useEffect(() => {
    let cancelled = false
    loadRows(targets)
      .then((r) => { if (!cancelled) { setRows(r.rows); setRekordboxOpen(r.rekordboxOpen) } })
      .catch((err: unknown) => { if (!cancelled) setError(err instanceof Error ? err.message : String(err)) })
    return () => { cancelled = true }
  }, [targets])

  const canConfirm = !!rows && canConfirmRemove(rows, rekordboxOpen, state)
  const deletions = rows ? rekordboxDeletions(rows, state) : 0
  const inRekordbox = rows?.filter((r) => !r.blocked && r.where === 'rekordbox').length ?? 0

  const confirm = async () => {
    if (!rows || !canConfirm) return
    setRemoving(true)
    setError(null)
    try {
      const result = await removeRows(rows, state.alsoRekordbox)
      onDone(result.done)
      if (result.failures.length === 0) onClose()
      else setFailures(result.failures)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setRemoving(false)
    }
  }

  const radio = (value: boolean, text: string) => (
    <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, cursor: 'pointer' }}>
      <input type="radio" name="also-rekordbox" checked={state.alsoRekordbox === value} disabled={removing}
        onChange={() => setState({ alsoRekordbox: value, acknowledged: false, typed: '' })} style={{ marginTop: 2 }} />
      <span>{text}</span>
    </label>
  )

  return (
    <div onClick={() => !removing && onClose()} style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
      <div role="dialog" aria-label={T.prepare.removeTrackDialog.sacarTema} onClick={(e) => e.stopPropagation()} style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, padding: 20, maxWidth: 520, width: '90%', maxHeight: '85vh', overflowY: 'auto', fontSize: 12, lineHeight: 1.6 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
          <AlertTriangle size={16} color={colors.danger} />
          <div style={{ fontWeight: 700, fontSize: 14 }}>{targets.length === 1 ? T.prepare.removeTrackDialog.sacarTema : T.prepare.removeTrackDialog.sacarTemas(targets.length)}</div>
        </div>

        {!rows && !error && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: colors.textFaint }}>
            <SkeletonLine width={140} height={12} />{T.prepare.removeTrackDialog.revisandoQueSeVaA}
          </div>
        )}
        {error && <div style={{ color: colors.danger, marginBottom: 10 }}>{error}</div>}

        {failures && (
          <>
            {failures.map((line) => <div key={line} style={{ color: colors.danger }}>{line}</div>)}
            <button style={{ ...buttonSmall, marginTop: 10 }} onClick={onClose}>{T.prepare.removeTrackDialog.cerrar}</button>
          </>
        )}

        {rows && !failures && (
          <>
            {inRekordbox > 0 && (
              <div style={{ marginBottom: 10 }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>{T.prepare.removeTrackDialog.tambienSacarloDeRekordbox}</div>
                {radio(false, T.prepare.removeTrackDialog.noSoloDePha)}
                {radio(true, T.prepare.removeTrackDialog.siTambienDeRekordbox)}
              </div>
            )}
            {rows.map((row) => (
              <div key={row.target.id} data-remove-row style={{ padding: '6px 0', borderTop: `1px solid ${colors.rowDivider}` }}>
                <div style={{ fontWeight: 600, fontSize: 13 }}>{row.preview?.title ?? row.target.label}</div>
                <div style={{ color: row.blocked ? colors.danger : colors.textDim }}>{outcomeText(row, state.alsoRekordbox)}</div>
                {state.alsoRekordbox && row.preview && (
                  <ul style={{ margin: '2px 0 0', paddingLeft: 18, color: colors.textDim }}>
                    {deleteConsequences(row.preview).map((line) => <li key={line}>{line}</li>)}
                  </ul>
                )}
              </div>
            ))}
            {deletions > 0 && rekordboxOpen && (
              <div style={{ color: colors.danger, margin: '10px 0', padding: '8px 10px', background: colors.dangerWash, borderRadius: 8 }}>
                {T.prepare.removeTrackDialog.cerraRekordboxParaPoderSacarlo}
              </div>
            )}
            <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, margin: '12px 0', cursor: 'pointer' }}>
              <input type="checkbox" checked={state.acknowledged} disabled={removing} onChange={(e) => setState({ ...state, acknowledged: e.target.checked })} style={{ marginTop: 2 }} />
              <span>{T.prepare.removeTrackDialog.entiendoLoQueVaA}</span>
            </label>
            {deletions > 1 && (
              <div style={{ marginBottom: 12 }}>
                {T.prepare.removeTrackDialog.escribi}<b>{removeConfirmPhrase(deletions)}</b>{T.prepare.removeTrackDialog.paraBorrar}{deletions}{T.prepare.removeTrackDialog.temasDeRekordbox}
                <input value={state.typed} disabled={removing} placeholder={removeConfirmPhrase(deletions)} onChange={(e) => setState({ ...state, typed: e.target.value })}
                  style={{ marginLeft: 8, background: colors.inputBg, border: `1px solid ${colors.inputBorder}`, borderRadius: 6, color: colors.text, padding: '4px 8px' }} />
              </div>
            )}
            <div style={{ display: 'flex', gap: 8 }}>
              <button disabled={!canConfirm || removing} style={canConfirm && !removing ? { ...buttonPrimary, background: colors.dangerSolid } : buttonDisabled} onClick={() => void confirm()}>
                {removing ? T.prepare.removeTrackDialog.sacando : T.prepare.removeTrackDialog.sacar}
              </button>
              <button disabled={removing} style={buttonSmall} onClick={onClose}>{T.prepare.removeTrackDialog.cancelar}</button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
