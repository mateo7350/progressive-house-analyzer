// "Eliminar/olvidar seleccionados" (point 2) - one dialog for a whole multi-select batch, splitting it into the
// tracks still in Rekordbox (go through delete-batch, same rigor as DeleteTrackDialog's single "Eliminar") and the
// ghost tracks that aren't (go through forget-batch, same lighter single-checkbox rigor as its "Olvidar"). Neither
// confirmation is weaker than its single-track equivalent - the batch delete phrase is just bound to the count
// instead of retyping every individual title, which is exactly the "sin tedio" part of the request.
import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle } from 'lucide-react'
import { colors, buttonPrimary, buttonDisabled, buttonSmall } from '../app/theme'
import { reviewApi } from './reviewApi'
import { SkeletonLine } from '../app/LoadingSkeleton'
import {
  DEFAULT_BATCH_DELETE_DIALOG_STATE, DEFAULT_BATCH_FORGET_DIALOG_STATE, batchDeleteConfirmPhrase, canConfirmBatchDelete, canConfirmBatchForget,
  failureLines, splitBatchTargets, succeededKeys,
  type BatchDeleteDialogState, type BatchDeletePreviewRow, type BatchForgetDialogState, type ReviewEntry,
} from './reviewLogic'

const smallBtn = buttonSmall

export default function BatchDeleteDialog({ keys, entries, rekordboxOpen, onClose, onDone }: {
  keys: string[]
  entries: ReviewEntry[]
  rekordboxOpen: boolean
  onClose: () => void
  onDone: (removedKeys: string[]) => void
}) {
  const { toDelete, toForget } = useMemo(() => splitBatchTargets(entries, new Set(keys)), [entries, keys])
  const nameByKey = useMemo(() => new Map(entries.map((e) => [e.key, e.name])), [entries])

  const [loading, setLoading] = useState(toDelete.length > 0)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [previews, setPreviews] = useState<BatchDeletePreviewRow[]>([])
  const [deleteDialog, setDeleteDialog] = useState<BatchDeleteDialogState>(DEFAULT_BATCH_DELETE_DIALOG_STATE)
  const [forgetDialog, setForgetDialog] = useState<BatchForgetDialogState>(DEFAULT_BATCH_FORGET_DIALOG_STATE)
  const [resultLines, setResultLines] = useState<string[] | null>(null)

  useEffect(() => {
    if (toDelete.length === 0) return
    let cancelled = false
    void reviewApi.deletePreviewBatch(toDelete).then((res) => {
      if (cancelled) return
      setLoading(false)
      if (res.ok) setPreviews(res.data.tracks)
      else setError(res.message)
    })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const canDelete = toDelete.length === 0 || canConfirmBatchDelete(toDelete.length, rekordboxOpen, deleteDialog)
  const canForget = toForget.length === 0 || canConfirmBatchForget(toForget.length, forgetDialog)
  const canRun = (toDelete.length > 0 || toForget.length > 0) && canDelete && canForget

  const handleRun = async () => {
    if (!canRun) return
    setRunning(true)
    setError(null)
    const lines: string[] = []
    let removed: string[] = []
    if (toDelete.length > 0) {
      const res = await reviewApi.deleteBatch(toDelete)
      if (!res.ok) {
        setError(res.message)
        setRunning(false)
        return
      }
      removed = removed.concat(succeededKeys(res.data.tracks))
      lines.push(...failureLines(res.data.tracks, nameByKey))
    }
    if (toForget.length > 0) {
      const res = await reviewApi.forgetBatch(toForget)
      if (!res.ok) {
        setError(res.message)
        setRunning(false)
        return
      }
      removed = removed.concat(succeededKeys(res.data.tracks))
      lines.push(...failureLines(res.data.tracks, nameByKey))
    }
    setRunning(false)
    onDone(removed)
    if (lines.length > 0) setResultLines(lines)
    else onClose()
  }

  return (
    <div
      onClick={() => !running && onClose()}
      style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}
    >
      <div onClick={(e) => e.stopPropagation()} style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, padding: 20, maxWidth: 520, width: '90%', maxHeight: '85vh', overflowY: 'auto' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
          <AlertTriangle size={16} color={colors.danger} />
          <div style={{ fontWeight: 700, fontSize: 14 }}>Eliminar/olvidar {keys.length} tracks</div>
        </div>

        {loading && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: colors.textFaint }}>
            <SkeletonLine width={140} height={12} /> Cargando vista previa…
          </div>
        )}
        {error && <div style={{ fontSize: 12, color: colors.danger, marginBottom: 10 }}>{error}</div>}

        {resultLines && (
          <div style={{ fontSize: 12, color: colors.warn, marginBottom: 14 }}>
            Algunos tracks no se pudieron procesar:
            <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{resultLines.map((l) => <li key={l}>{l}</li>)}</ul>
          </div>
        )}

        {!loading && !error && !resultLines && (
          <>
            {toDelete.length > 0 && (
              <div style={{ marginBottom: 14, paddingBottom: toForget.length > 0 ? 14 : 0, borderBottom: toForget.length > 0 ? `1px solid ${colors.cardBorder}` : 'none' }}>
                <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 4 }}>Eliminar de Rekordbox ({toDelete.length})</div>
                <ul style={{ margin: '0 0 8px', paddingLeft: 18, fontSize: 11.5, color: colors.textDim, maxHeight: 120, overflowY: 'auto' }}>
                  {previews.map((p) => <li key={p.key}>{p.ok ? p.title : `${nameByKey.get(p.key) ?? p.key}: ${p.message ?? p.error}`}</li>)}
                </ul>
                {rekordboxOpen && (
                  <div style={{ fontSize: 12, color: colors.danger, marginBottom: 8, padding: '8px 10px', background: colors.dangerWash, borderRadius: 8 }}>
                    Cerrá Rekordbox para poder borrar estos tracks.
                  </div>
                )}
                <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, marginBottom: 8, cursor: 'pointer', fontSize: 12 }}>
                  <input type="checkbox" checked={deleteDialog.acknowledged} onChange={(e) => setDeleteDialog((d) => ({ ...d, acknowledged: e.target.checked }))} style={{ marginTop: 2 }} />
                  <span>Entiendo que esto borra {toDelete.length} {toDelete.length === 1 ? 'track' : 'tracks'} de Rekordbox y mueve sus archivos de audio.</span>
                </label>
                <div style={{ fontSize: 12, marginBottom: 4 }}>
                  Para confirmar, escribí: <b>{batchDeleteConfirmPhrase(toDelete.length)}</b>
                </div>
                <input
                  value={deleteDialog.typedConfirmation}
                  onChange={(e) => setDeleteDialog((d) => ({ ...d, typedConfirmation: e.target.value }))}
                  placeholder={batchDeleteConfirmPhrase(toDelete.length)}
                  style={{ width: '100%', boxSizing: 'border-box', background: colors.inputBg, border: `1px solid ${colors.inputBorder}`, color: colors.text, borderRadius: 6, padding: '6px 8px', fontSize: 12 }}
                />
              </div>
            )}

            {toForget.length > 0 && (
              <div style={{ marginBottom: 14 }}>
                <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 4 }}>Olvidar (ya no están en Rekordbox) ({toForget.length})</div>
                <ul style={{ margin: '0 0 8px', paddingLeft: 18, fontSize: 11.5, color: colors.textDim, maxHeight: 120, overflowY: 'auto' }}>
                  {toForget.map((k) => <li key={k}>{nameByKey.get(k) ?? k}</li>)}
                </ul>
                <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, cursor: 'pointer', fontSize: 12 }}>
                  <input type="checkbox" checked={forgetDialog.acknowledged} onChange={(e) => setForgetDialog({ acknowledged: e.target.checked })} style={{ marginTop: 2 }} />
                  <span>Entiendo: esto solo saca estos {toForget.length} {toForget.length === 1 ? 'track' : 'tracks'} de la lista de PHA, no toca Rekordbox.</span>
                </label>
              </div>
            )}

            <div style={{ display: 'flex', gap: 8 }}>
              <button disabled={!canRun || running} style={canRun && !running ? { ...buttonPrimary, background: colors.dangerSolid } : buttonDisabled} onClick={() => void handleRun()}>
                {running ? 'Procesando…' : 'Confirmar'}
              </button>
              <button disabled={running} style={smallBtn} onClick={onClose}>Cancelar</button>
            </div>
          </>
        )}

        {resultLines && (
          <div style={{ display: 'flex', gap: 8 }}>
            <button style={smallBtn} onClick={onClose}>Cerrar</button>
          </div>
        )}
      </div>
    </div>
  )
}
