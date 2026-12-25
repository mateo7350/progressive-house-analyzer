// «Cambiar el orden» of one Rekordbox playlist: move tracks up or down, take some out, then one confirmed write. The
// draft logic is in playlistOrderLogic.ts; the write is reviewApi.playlistEdit (all-or-nothing, with a backup, in Python).
import { AnimatePresence } from 'motion/react'
import { Folding } from '../app/ui/Folding'
import { useState } from 'react'
import { ChevronDown, ChevronUp, X } from 'lucide-react'
import { colors, buttonSmall } from '../app/theme'
import { reviewApi } from '../prepare/reviewApi'
import type { PlaylistView } from '../api/reviewSchemas'
import { formatDuration } from './playlistView'
import { hasRepeats, isDirty, move, movedCount, putBack, removedIds, startDraft, take } from './playlistOrderLogic'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'

type Phase = 'editing' | 'confirming' | 'saving' | 'saved'

const iconButton = { ...buttonSmall, padding: '3px 6px', display: 'inline-flex', alignItems: 'center' } as const

export default function PlaylistOrderEditor({ playlistId, name, contentIds, tracks, onClose, onSaved }: {
  playlistId: string
  name: string
  contentIds: string[]
  tracks: PlaylistView['tracks']
  onClose: () => void
  onSaved: () => void
}) {
  const t = T.library.playlistOrderEditor
  const [draft, setDraft] = useState(() => startDraft(contentIds))
  const [phase, setPhase] = useState<Phase>('editing')
  const [error, setError] = useState('')
  const repeats = hasRepeats(contentIds)
  const dirty = isDirty(draft)
  const removed = removedIds(draft)
  const empty = draft.order.length === 0
  const canSave = dirty && !repeats && !empty
  const label = (id: string) => ({ title: tracks[id]?.title || id, artist: tracks[id]?.artist || '' })

  const save = async () => {
    setPhase('saving')
    setError('')
    const res = await reviewApi.playlistEdit(playlistId, draft.order, draft.original)
    if (!res.ok) {
      setError(res.message || t.noSePudoGuardar)
      setPhase('editing')
      return
    }
    setDraft(startDraft(res.data.order))
    setPhase('saved')
    onSaved()
  }

  return (
    <div data-playlist-order-editor style={{ flex: 1, minWidth: 0, border: `1px solid ${colors.cardBorder}`, borderRadius: 14, background: colors.bg, padding: '14px 16px' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, flexWrap: 'wrap', marginBottom: 4 }}>
        <div style={{ fontSize: 15, fontWeight: 700 }}>{t.titulo(name)}</div>
        <div style={{ flex: 1 }} />
        <Button onClick={onClose} disabled={phase === 'saving'}>{dirty && phase !== 'saved' ? t.descartar : t.cerrar}</Button>
      </div>
      <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 10 }}>{t.explicacion}</div>
      {repeats && <Notice kind="warn" role="alert" style={{ fontSize: 12, marginBottom: 8 }}>{t.conRepetidos}</Notice>}
      {error && <Notice kind="error" role="alert" data-order-error style={{ fontSize: 12, marginBottom: 8 }}>{error}</Notice>}
      {phase === 'saved' && <Notice kind="ok" role="status" data-order-saved style={{ fontSize: 12, marginBottom: 8 }}>{t.guardado(draft.order.length)}</Notice>}

      {phase !== 'saved' && (
        <div style={{ marginBottom: 10, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          {phase === 'editing' && <Button kind="primary" disabled={!canSave} onClick={() => setPhase('confirming')}>{t.guardar}</Button>}
          <span data-order-summary style={{ fontSize: 12, color: colors.textDim }}>{dirty ? t.cambios(movedCount(draft), removed.length) : t.sinCambios}</span>
        </div>
      )}

      <AnimatePresence initial={false}>{(phase === 'confirming' || phase === 'saving') && (
        <Folding key="confirm">
          <div role="dialog" aria-label={t.guardar} data-order-confirm style={{ marginBottom: 12, border: `1px solid ${colors.buttonBorder}`, borderRadius: 10, padding: '12px 14px', background: colors.card }}>
            <div style={{ fontWeight: 700, marginBottom: 4 }}>{t.confirmarTitulo(name, draft.order.length)}</div>
            <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 10 }}>{t.confirmarAviso}</div>
            <div style={{ display: 'flex', gap: 10 }}>
              <Button kind="primary" disabled={phase === 'saving'} onClick={() => void save()}>{phase === 'saving' ? t.guardando : t.siGuardar}</Button>
              <Button disabled={phase === 'saving'} onClick={() => setPhase('editing')}>{t.volver}</Button>
            </div>
          </div>
        </Folding>
      )}</AnimatePresence>

      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
        <thead>
          <tr style={{ color: colors.textFaint, textAlign: 'left', fontSize: 11 }}>
            <th style={{ width: 36, padding: '4px 6px' }}>#</th>
            <th style={{ padding: '4px 6px' }}>{t.columnaTema}</th>
            <th style={{ padding: '4px 6px' }}>{t.bpm}</th>
            <th style={{ padding: '4px 6px' }}>{T.library.playlistTable.tono}</th>
            <th style={{ padding: '4px 6px' }}>{T.library.playlistTable.dur}</th>
            <th style={{ width: 120 }} />
          </tr>
        </thead>
        <tbody>
          {draft.order.map((id, i) => {
            const { title, artist } = label(id)
            const rb = tracks[id]
            return (
              <tr key={id} data-order-row={id} style={{ borderTop: `1px solid ${colors.divider}` }}>
                <td style={{ padding: '6px', color: colors.textFaint }}>{i + 1}</td>
                <td style={{ padding: '6px', maxWidth: 0, width: '100%' }}>
                  <div style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={title}>{title}</div>
                  <div style={{ color: colors.textDim, fontSize: 11, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{artist}</div>
                </td>
                <td style={{ padding: '6px' }}>{rb?.bpm !== null && rb?.bpm !== undefined ? Math.round(rb.bpm * 10) / 10 : '—'}</td>
                <td style={{ padding: '6px' }}>{rb?.key ?? '—'}</td>
                <td style={{ padding: '6px' }}>{formatDuration(rb?.durationSeconds ?? null)}</td>
                <td style={{ padding: '6px', whiteSpace: 'nowrap', textAlign: 'right' }}>
                  {phase !== 'saved' && !repeats && (
                    <>
                      <button style={iconButton} title={t.subir} aria-label={t.subir} disabled={i === 0 || phase !== 'editing'} onClick={() => setDraft(move(draft, i, -1))}><ChevronUp size={14} /></button>{' '}
                      <button style={iconButton} title={t.bajar} aria-label={t.bajar} disabled={i === draft.order.length - 1 || phase !== 'editing'} onClick={() => setDraft(move(draft, i, 1))}><ChevronDown size={14} /></button>{' '}
                      <button style={iconButton} title={t.sacarDeLaPlaylist} aria-label={t.sacarDeLaPlaylist} disabled={phase !== 'editing'} onClick={() => setDraft(take(draft, i))}><X size={14} /></button>
                    </>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      {removed.length > 0 && phase !== 'saved' && (
        <div data-order-removed style={{ marginTop: 12, fontSize: 12 }}>
          <div style={{ color: colors.textDim, marginBottom: 4 }}>{t.sacados(removed.length)}</div>
          {removed.map((id) => (
            <div key={id} style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '2px 0' }}>
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: colors.textDim }}>{label(id).title}</span>
              <Button small disabled={phase !== 'editing'} onClick={() => setDraft(putBack(draft, id))}>{t.volverAPoner}</Button>
            </div>
          ))}
        </div>
      )}
      {empty && phase === 'editing' && <Notice kind="warn" style={{ fontSize: 12, marginTop: 8 }}>{t.vacia}</Notice>}

    </div>
  )
}
