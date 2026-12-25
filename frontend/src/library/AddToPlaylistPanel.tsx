// «Agregar a una playlist»: pick the destination (an existing normal playlist) and the tracks; they go at the END and nothing
// already there moves. One confirmed write (reviewApi.playlistAdd: all-or-nothing, with a backup, in Python).
import { AnimatePresence } from 'motion/react'
import { Folding } from '../app/ui/Folding'
import { useMemo, useState } from 'react'
import { colors, inputStyle } from '../app/theme'
import { reviewApi } from '../prepare/reviewApi'
import type { PlaylistView } from '../api/reviewSchemas'
import { addable, playlistTargets } from './addToPlaylistLogic'
import TrackPicker from './TrackPicker'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Select } from '../app/ui/Select'
import { Button } from '../app/ui/Button'

type Phase = 'editing' | 'confirming' | 'saving' | 'saved'

export default function AddToPlaylistPanel({ view, initialPlaylistId, onClose, onAdded }: {
  view: PlaylistView
  /** the playlist the person is looking at, when it is a normal one */
  initialPlaylistId: string | null
  onClose: () => void
  /** tracks were written: the screen reads Rekordbox again */
  onAdded: () => void
}) {
  const t = T.library.addToPlaylistPanel
  const targets = useMemo(() => playlistTargets(view.tree), [view.tree])
  const [targetId, setTargetId] = useState<string>(initialPlaylistId && targets.some((x) => x.id === initialPlaylistId) ? initialPlaylistId : (targets[0]?.id ?? ''))
  const [picked, setPicked] = useState<string[]>([])
  const [phase, setPhase] = useState<Phase>('editing')
  const [error, setError] = useState('')
  const [savedCount, setSavedCount] = useState(0)
  const target = targets.find((x) => x.id === targetId)
  const alreadyIn = useMemo(() => new Set(target?.contentIds ?? []), [target])
  const toAdd = addable(picked, target)
  const canAdd = !!target && toAdd.length > 0
  const editing = phase === 'editing'

  const add = async () => {
    if (!target) return
    setPhase('saving')
    setError('')
    const res = await reviewApi.playlistAdd(target.id, toAdd, target.contentIds)
    if (!res.ok) {
      setError(res.message || t.noSePudoAgregar)
      setPhase('editing')
      return
    }
    setSavedCount(res.data.added.length)
    setPhase('saved')
    onAdded()
  }

  return (
    <div data-add-to-playlist style={{ flex: 1, minWidth: 0, border: `1px solid ${colors.cardBorder}`, borderRadius: 14, background: colors.bg, padding: '14px 16px' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, marginBottom: 4 }}>
        <div style={{ fontSize: 15, fontWeight: 700, flex: 1 }}>{t.titulo}</div>
        <Button onClick={onClose} disabled={phase === 'saving'}>{phase === 'saved' ? t.cerrar : t.cancelar}</Button>
      </div>
      <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 12 }}>{t.explicacion}</div>
      {error && <Notice kind="error" role="alert" data-add-error style={{ fontSize: 12, marginBottom: 8 }}>{error}</Notice>}
      {phase === 'saved' && <Notice kind="ok" role="status" data-add-saved style={{ fontSize: 12, marginBottom: 8 }}>{t.agregados(savedCount, target?.label ?? '')}</Notice>}

      {phase !== 'saved' && (
        <>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: colors.textDim, maxWidth: 420, marginBottom: 12 }}>
            {t.aQuePlaylist}
            <Select data-add-target style={inputStyle} value={targetId} disabled={!editing} onChange={(e) => { setTargetId(e.target.value); setPicked([]) }}>
              {targets.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
            </Select>
          </label>
          <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 4 }}>{t.tracks}</div>
          <TrackPicker tracks={view.tracks} picked={picked} onChange={setPicked} disabled={!editing} alreadyIn={alreadyIn} countText={t.elegidos(toAdd.length)} />
          <div style={{ marginTop: 14 }}>
            {editing && <Button kind="primary" disabled={!canAdd} onClick={() => setPhase('confirming')}>{t.agregar}</Button>}
          </div>
        </>
      )}

      <AnimatePresence initial={false}>{(phase === 'confirming' || phase === 'saving') && target && (
        <Folding key="confirm">
          <div role="dialog" aria-label={t.agregar} data-add-confirm style={{ marginTop: 12, border: `1px solid ${colors.buttonBorder}`, borderRadius: 10, padding: '12px 14px', background: colors.card }}>
            <div style={{ fontWeight: 700, marginBottom: 4 }}>{t.confirmarTitulo(toAdd.length, target.label)}</div>
            <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 10 }}>{t.confirmarAviso}</div>
            <div style={{ display: 'flex', gap: 10 }}>
              <Button kind="primary" disabled={phase === 'saving'} onClick={() => void add()}>{phase === 'saving' ? t.agregando : t.siAgregar}</Button>
              <Button disabled={phase === 'saving'} onClick={() => setPhase('editing')}>{t.volver}</Button>
            </div>
          </div>
        </Folding>
      )}</AnimatePresence>
    </div>
  )
}
