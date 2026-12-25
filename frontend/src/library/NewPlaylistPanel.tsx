// «Nueva playlist»: name, where it goes (the start or an existing folder) and, optionally, the tracks. One confirmed write
// (reviewApi.playlistCreate: all-or-nothing, with a backup, in Python). The rules are in newPlaylistLogic.ts.
import { AnimatePresence } from 'motion/react'
import { Folding } from '../app/ui/Folding'
import { useMemo, useState } from 'react'
import { colors, inputStyle } from '../app/theme'
import { reviewApi } from '../prepare/reviewApi'
import type { PlaylistView } from '../api/reviewSchemas'
import { folderOptions, nameProblem } from './newPlaylistLogic'
import TrackPicker from './TrackPicker'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Select } from '../app/ui/Select'
import { Button } from '../app/ui/Button'

type Phase = 'editing' | 'confirming' | 'saving' | 'saved'

export default function NewPlaylistPanel({ view, onClose, onCreated }: {
  view: PlaylistView
  onClose: () => void
  /** a playlist was written: the screen reads Rekordbox again and shows it */
  onCreated: (playlistId: string) => void
}) {
  const t = T.library.newPlaylistPanel
  const [name, setName] = useState('')
  const [parentId, setParentId] = useState<string | null>(null)
  const [picked, setPicked] = useState<string[]>([])
  const [phase, setPhase] = useState<Phase>('editing')
  const [error, setError] = useState('')
  const [createdName, setCreatedName] = useState('')
  const folders = useMemo(() => folderOptions(view.tree, t.alPrincipio), [view.tree, t.alPrincipio])
  const problem = nameProblem(name, parentId, view.tree)
  const canCreate = problem === null
  const problemText = problem === 'invalid' ? t.nombreInvalido : problem === 'repeated' ? t.nombreRepetido : name.trim() === '' && name !== '' ? t.nombreVacio : ''
  const folderLabel = folders.find((f) => f.id === parentId)?.label ?? ''
  const where = parentId === null ? t.enLaRaiz : t.enLaCarpeta(folderLabel)
  const editing = phase === 'editing'

  const create = async () => {
    setPhase('saving')
    setError('')
    const res = await reviewApi.playlistCreate(name.trim(), parentId, picked)
    if (!res.ok) {
      setError(res.message || t.noSePudoCrear)
      setPhase('editing')
      return
    }
    setCreatedName(res.data.name)
    setPhase('saved')
    onCreated(res.data.playlistId)
  }

  return (
    <div data-new-playlist style={{ flex: 1, minWidth: 0, border: `1px solid ${colors.cardBorder}`, borderRadius: 14, background: colors.bg, padding: '14px 16px' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, marginBottom: 4 }}>
        <div style={{ fontSize: 15, fontWeight: 700, flex: 1 }}>{t.titulo}</div>
        <Button onClick={onClose} disabled={phase === 'saving'}>{phase === 'saved' ? t.cerrar : t.cancelar}</Button>
      </div>
      <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 12 }}>{t.explicacion}</div>
      {error && <Notice kind="error" role="alert" data-new-playlist-error style={{ fontSize: 12, marginBottom: 8 }}>{error}</Notice>}
      {phase === 'saved' && <Notice kind="ok" role="status" data-new-playlist-saved style={{ fontSize: 12, marginBottom: 8 }}>{t.creada(createdName)}</Notice>}

      {phase !== 'saved' && (
        <>
          <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', marginBottom: 12 }}>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: colors.textDim, flex: '1 1 260px' }}>
              {t.nombre}
              <input style={inputStyle} value={name} placeholder={t.nombrePlaceholder} disabled={!editing} maxLength={200} onChange={(e) => setName(e.target.value)} />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: colors.textDim, flex: '1 1 220px' }}>
              {t.dondeVa}
              <Select style={inputStyle} value={parentId ?? ''} disabled={!editing} onChange={(e) => setParentId(e.target.value === '' ? null : e.target.value)}>
                {folders.map((f) => <option key={f.id ?? 'root'} value={f.id ?? ''}>{`${'\u00A0\u00A0'.repeat(Math.max(0, f.depth - 1))}${f.label}`}</option>)}
              </Select>
            </label>
          </div>
          {problemText && <Notice kind="warn" role="alert" data-new-playlist-problem style={{ fontSize: 12, marginBottom: 8 }}>{problemText}</Notice>}

          <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 4 }}>{t.temas}</div>
          <TrackPicker tracks={view.tracks} picked={picked} onChange={setPicked} disabled={!editing} countText={t.elegidos(picked.length)} />

          <div style={{ marginTop: 14 }}>
            {editing && <Button kind="primary" disabled={!canCreate} onClick={() => setPhase('confirming')}>{t.crear}</Button>}
          </div>
        </>
      )}

      <AnimatePresence initial={false}>{(phase === 'confirming' || phase === 'saving') && (
        <Folding key="confirm">
          <div role="dialog" aria-label={t.crear} data-new-playlist-confirm style={{ marginTop: 12, border: `1px solid ${colors.buttonBorder}`, borderRadius: 10, padding: '12px 14px', background: colors.card }}>
            <div style={{ fontWeight: 700, marginBottom: 4 }}>{t.confirmarTitulo(name.trim(), where, picked.length)}</div>
            <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 10 }}>{t.confirmarAviso}</div>
            <div style={{ display: 'flex', gap: 10 }}>
              <Button kind="primary" disabled={phase === 'saving'} onClick={() => void create()}>{phase === 'saving' ? t.creando : t.siCrear}</Button>
              <Button disabled={phase === 'saving'} onClick={() => setPhase('editing')}>{t.volver}</Button>
            </div>
          </div>
        </Folding>
      )}</AnimatePresence>
    </div>
  )
}
