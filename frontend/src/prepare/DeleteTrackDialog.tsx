// "Eliminar track" - shared by "Para revisar" and "Vocales": a track the user identifies as basura/duplicado.
// Deletes it in Rekordbox (verified, all-or-nothing - see scripts/rekordbox_writers/delete_track_v1.py), moves
// its audio file to an "Eliminados" folder (never deletes it from disk directly), and cleans up PHA's own saved
// decisions/answers/registry entry. NEVER runs without the user seeing the exact preview and confirming twice
// (an explicit checkbox + typing the track's own title back) - see reviewLogic.canConfirmDelete.
import { useEffect, useState } from 'react'
import { AlertTriangle, Trash2 } from 'lucide-react'
import { colors, buttonPrimary, buttonDisabled, buttonSecondary } from '../app/theme'
import { reviewApi } from './reviewApi'
import {
  DEFAULT_DELETE_DIALOG_STATE, DEFAULT_FORGET_DIALOG_STATE, canConfirmDelete, canConfirmForget, deleteConsequences,
  type DeleteDialogState, type DeletePreview, type ForgetDialogState,
} from './reviewLogic'

const smallBtn = { ...buttonSecondary, padding: '3px 8px', fontSize: 11 } as const

export default function DeleteTrackDialog({ entryKey, onDeleted }: { entryKey: string; onDeleted: (key: string) => void }) {
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [preview, setPreview] = useState<DeletePreview | null>(null)
  const [error, setError] = useState<string | null>(null)
  // NOT_IN_REKORDBOX means this is a ghost: already deleted by hand in Rekordbox (and its audio file), so the
  // usual "Eliminar" preview has nothing to show - offer "Olvidar" instead (see forgotten_tracks.py), with a
  // single checkbox rather than the exact-title retype: there's nothing left in Rekordbox to lose.
  const [ghost, setGhost] = useState(false)
  const [dialog, setDialog] = useState<DeleteDialogState>(DEFAULT_DELETE_DIALOG_STATE)
  const [forgetDialog, setForgetDialog] = useState<ForgetDialogState>(DEFAULT_FORGET_DIALOG_STATE)
  const [forgetting, setForgetting] = useState(false)

  useEffect(() => {
    if (!open) return
    setLoading(true)
    setError(null)
    setPreview(null)
    setGhost(false)
    setDialog(DEFAULT_DELETE_DIALOG_STATE)
    setForgetDialog(DEFAULT_FORGET_DIALOG_STATE)
    void reviewApi.deletePreview(entryKey).then((res) => {
      setLoading(false)
      if (res.ok) setPreview(res.data)
      else if (res.error === 'NOT_IN_REKORDBOX') setGhost(true)
      else setError(res.message)
    })
  }, [open, entryKey])

  const canConfirm = canConfirmDelete(preview, dialog)
  const canForget = canConfirmForget(forgetDialog)

  const handleDelete = async () => {
    if (!canConfirm) return
    setDeleting(true)
    setError(null)
    const res = await reviewApi.deleteTrack(entryKey)
    setDeleting(false)
    if (!res.ok) {
      setError(res.message)
      return
    }
    setOpen(false)
    onDeleted(entryKey)
  }

  const handleForget = async () => {
    if (!canForget) return
    setForgetting(true)
    setError(null)
    const res = await reviewApi.forgetTrack(entryKey)
    setForgetting(false)
    if (!res.ok) {
      setError(res.message)
      return
    }
    setOpen(false)
    onDeleted(entryKey)
  }

  return (
    <>
      <button style={{ ...smallBtn, color: colors.danger }} onClick={() => setOpen(true)}>
        <Trash2 size={11} style={{ marginRight: 4, verticalAlign: -1 }} />Eliminar
      </button>
      {open && (
        <div
          onClick={() => !deleting && setOpen(false)}
          style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}
        >
          <div onClick={(e) => e.stopPropagation()} style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, padding: 20, maxWidth: 460, width: '90%' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
              <AlertTriangle size={16} color={colors.danger} />
              <div style={{ fontWeight: 700, fontSize: 14 }}>Eliminar track</div>
            </div>

            {loading && <div style={{ fontSize: 12, color: colors.textFaint }}>Cargando vista previa…</div>}
            {error && <div style={{ fontSize: 12, color: colors.danger, marginBottom: 10 }}>{error}</div>}

            {ghost && (
              <>
                <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 12, lineHeight: 1.6 }}>
                  Este track ya no está en Rekordbox: no hay nada que borrar ahí. Si lo borraste a mano (junto con
                  su archivo de audio), podés sacarlo de esta lista de PHA - no se pierde nada del lado de
                  Rekordbox porque ahí ya no hay nada. Si el track se vuelve a importar más adelante, va a aparecer
                  de nuevo por su cuenta.
                </div>
                <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, marginBottom: 12, cursor: 'pointer', fontSize: 12 }}>
                  <input
                    type="checkbox"
                    checked={forgetDialog.acknowledged}
                    onChange={(e) => setForgetDialog({ acknowledged: e.target.checked })}
                    style={{ marginTop: 2 }}
                  />
                  <span>Entiendo: esto solo saca el track de la lista de PHA, no toca Rekordbox.</span>
                </label>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    disabled={!canForget || forgetting}
                    style={canForget && !forgetting ? { ...buttonPrimary, background: colors.dangerSolid } : buttonDisabled}
                    onClick={() => void handleForget()}
                  >
                    {forgetting ? 'Olvidando…' : 'Olvidar track'}
                  </button>
                  <button disabled={forgetting} style={smallBtn} onClick={() => setOpen(false)}>Cancelar</button>
                </div>
              </>
            )}

            {preview && (
              <>
                <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 4 }}>{preview.title}</div>
                <div style={{ fontSize: 10.5, color: colors.textFaint, marginBottom: 10, wordBreak: 'break-all' }}>{preview.path}</div>

                {preview.rekordboxOpen && (
                  <div style={{ fontSize: 12, color: colors.danger, marginBottom: 10, padding: '8px 10px', background: colors.dangerWash, borderRadius: 8 }}>
                    Cerrá Rekordbox para poder borrar este track.
                  </div>
                )}

                <ul style={{ margin: '0 0 12px', paddingLeft: 18, fontSize: 12, lineHeight: 1.6, color: colors.textDim }}>
                  {deleteConsequences(preview).map((line) => <li key={line}>{line}</li>)}
                </ul>

                <div style={{ fontSize: 11.5, color: colors.textDim, marginBottom: 10, lineHeight: 1.6 }}>
                  El track se borra de Rekordbox y el archivo de audio se mueve a una carpeta «Eliminados» junto a él - nunca se borra del disco directamente.
                </div>

                <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, marginBottom: 10, cursor: 'pointer', fontSize: 12 }}>
                  <input
                    type="checkbox"
                    checked={dialog.acknowledged}
                    onChange={(e) => setDialog((d) => ({ ...d, acknowledged: e.target.checked }))}
                    style={{ marginTop: 2 }}
                  />
                  <span>Entiendo que esto borra el track de Rekordbox y mueve su archivo de audio.</span>
                </label>

                <div style={{ fontSize: 12, marginBottom: 4 }}>
                  Para confirmar, escribí el nombre exacto del track: <b>{preview.title}</b>
                </div>
                <input
                  value={dialog.typedConfirmation}
                  onChange={(e) => setDialog((d) => ({ ...d, typedConfirmation: e.target.value }))}
                  placeholder={preview.title}
                  style={{ width: '100%', boxSizing: 'border-box', background: colors.inputBg, border: `1px solid ${colors.inputBorder}`, color: colors.text, borderRadius: 6, padding: '6px 8px', fontSize: 12, marginBottom: 14 }}
                />

                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    disabled={!canConfirm || deleting}
                    style={canConfirm && !deleting ? { ...buttonPrimary, background: colors.dangerSolid } : buttonDisabled}
                    onClick={() => void handleDelete()}
                  >
                    {deleting ? 'Eliminando…' : 'Eliminar definitivamente'}
                  </button>
                  <button disabled={deleting} style={smallBtn} onClick={() => setOpen(false)}>Cancelar</button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </>
  )
}
