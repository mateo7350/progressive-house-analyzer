// «Cambiar el orden» of one Rekordbox playlist, a screen of its own: drag the tracks or move them with the arrows, take
// some out, and see what meets between one and the next as it changes. One press of «Guardar en Rekordbox» writes it.
// The draft logic is in playlistOrderLogic.ts; the write is reviewApi.playlistEdit (all-or-nothing, with a backup, and
// read back, in Python).
import { useRef, useState, type DragEvent } from 'react'
import { AnimatePresence } from 'motion/react'
import * as m from 'motion/react-m'
import { ChevronDown, ChevronLeft, ChevronUp, GripVertical, X } from 'lucide-react'
import { colors } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { reviewApi } from '../prepare/reviewApi'
import { formatDuration, junction, type TrackRow } from './playlistView'
import { hasRepeats, isDirty, move, moveTo, movedCount, putBack, removedIds, startDraft, take } from './playlistOrderLogic'
import { writeFailure, type WriteFailure } from './writeFailure'
import { JunctionLine } from './PlaylistTable'
import { HarmonicStrip } from './trackBits'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { ActionBar } from '../app/ui/ActionBar'
import { ErrorBox } from '../app/ui/ErrorBox'

type Phase = 'editing' | 'saving' | 'saved'

const clip = { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } as const

export default function PlaylistOrderEditor({ playlistId, name, contentIds, rows, onClose, onSaved }: {
  playlistId: string
  name: string
  contentIds: string[]
  /** the playlist's tracks as the list shows them */
  rows: TrackRow[]
  onClose: () => void
  onSaved: () => void
}) {
  const t = T.library.biblio
  const o = T.library.playlistOrderEditor
  const [draft, setDraft] = useState(() => startDraft(contentIds))
  const [phase, setPhase] = useState<Phase>('editing')
  const [failure, setFailure] = useState<WriteFailure | null>(null)
  const dragged = useRef<number | null>(null)
  const repeats = hasRepeats(contentIds)
  const dirty = isDirty(draft)
  const removed = removedIds(draft)
  const empty = draft.order.length === 0
  const editing = phase === 'editing' && !repeats
  const byId = new Map(rows.map((r) => [r.contentId, r]))
  const title = (id: string) => byId.get(id)?.title ?? id

  const save = async () => {
    setPhase('saving')
    setFailure(null)
    const res = await reviewApi.playlistEdit(playlistId, draft.order, draft.original)
    if (!res.ok) {
      setFailure(writeFailure(res, t.noSeGuardo, t.noSeCambio))
      setPhase('editing')
      return
    }
    setDraft(startDraft(res.data.order))
    setPhase('saved')
    onSaved()
  }

  // Where the dragged track goes, from where the rows are laid out: not from the row under the pointer, which while the
  // others slide is a different one at every moment. It moves once the pointer passes the middle of the other row.
  const dragOver = (e: DragEvent<HTMLOListElement>) => {
    const from = dragged.current
    if (from === null) return
    e.preventDefault()
    const items = [...e.currentTarget.children] as HTMLElement[]
    const y = e.clientY - e.currentTarget.getBoundingClientRect().top
    const found = items.findIndex((li) => y < li.offsetTop + li.offsetHeight)
    const to = found === -1 ? items.length - 1 : found
    const li = items[to]
    if (!li || to === from) return
    const past = y - (li.offsetTop + li.offsetHeight / 2)
    if (to > from ? past < -2 : past > 2) return
    dragged.current = to
    setDraft((d) => moveTo(d, from, to))
  }

  const arrow = (label: string, disabled: boolean, onClick: () => void, icon: React.ReactNode) => (
    <Button kind="text" small aria-label={label} title={label} disabled={disabled} onClick={onClick} style={{ padding: '0 6px' }}>{icon}</Button>
  )

  return (
    <div data-playlist-order-editor style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      {/* no scroll anchoring: with it the page jumps to follow a row that moved, under the pointer that is dragging */}
      <div style={{ flex: 1, minHeight: 0, overflow: 'auto', overflowAnchor: 'none', padding: '28px 32px 16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', marginBottom: 18 }}>
          <Button kind="text" onClick={onClose} disabled={phase === 'saving'}><ChevronLeft size={16} aria-hidden />{t.titulo}</Button>
          <h1 style={{ fontSize: 22, fontWeight: 800, margin: 0 }}>{t.ordenDe(name)}</h1>
          <span style={{ flex: 1 }} />
          <span style={{ fontSize: 13, color: colors.textFaint }}>{t.arrastra}</span>
        </div>
        {repeats && <Notice kind="warn" role="alert" style={{ fontSize: 13, marginBottom: 10 }}>{o.conRepetidos}</Notice>}

        <ol onDragOver={dragOver} style={{ position: 'relative', listStyle: 'none', margin: 0, padding: 0, borderTop: `1px solid ${colors.divider}` }}>
          <AnimatePresence initial={false}>
            {draft.order.map((id, i) => {
              const r = byId.get(id)
              const next = byId.get(draft.order[i + 1] ?? '')
              return (
                <m.li key={repeats ? `${id}#${i}` : id} layout="position" exit={{ opacity: 0, height: 0 }} data-order-row={id}
                  style={{ borderBottom: `1px solid ${colors.divider}`, background: colors.bg, overflow: 'hidden' }}>
                  <div
                    draggable={editing}
                    onDragStart={(e) => { dragged.current = i; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', id) }}
                    onDragEnd={() => { dragged.current = null }}
                    onDrop={(e) => e.preventDefault()}
                    style={{ display: 'grid', gridTemplateColumns: '24px 32px minmax(0,1fr) 48px 48px minmax(80px, 22%) 52px 108px', alignItems: 'center', gap: 10, padding: '8px 4px', fontSize: 13 }}
                  >
                    <span title={t.arrastrar(title(id))} style={{ display: 'flex', color: colors.textFaint, cursor: editing ? 'grab' : 'default' }}>{editing && <GripVertical size={15} aria-hidden />}</span>
                    <span style={{ color: colors.textFaint, fontSize: 12 }}>{i + 1}</span>
                    <span style={{ minWidth: 0 }}>
                      <div style={{ ...clip, fontWeight: 700, fontSize: 14 }} title={title(id)}>{title(id)}</div>
                      <div style={{ ...clip, color: colors.textDim, fontSize: 12 }}>{artistLabel(r?.artist ?? null)}</div>
                    </span>
                    <span>{r && r.bpm !== null ? Math.round(r.bpm * 10) / 10 : '—'}</span>
                    <span>{r?.tone ?? '—'}</span>
                    <span>{r && <HarmonicStrip segments={r.segments} durationSeconds={r.durationSeconds} pending={r.pending} />}</span>
                    <span>{formatDuration(r?.durationSeconds ?? null)}</span>
                    <span style={{ display: 'flex', justifyContent: 'flex-end' }}>
                      {phase !== 'saved' && !repeats && (
                        <>
                          {arrow(o.subir, i === 0 || !editing, () => setDraft(move(draft, i, -1)), <ChevronUp size={15} aria-hidden />)}
                          {arrow(o.bajar, i === draft.order.length - 1 || !editing, () => setDraft(move(draft, i, 1)), <ChevronDown size={15} aria-hidden />)}
                          {arrow(o.sacarDeLaPlaylist, !editing, () => setDraft(take(draft, i)), <X size={15} aria-hidden />)}
                        </>
                      )}
                    </span>
                  </div>
                  {r && next && <div data-junction style={{ padding: '0 4px 7px 80px', fontSize: 11.5, color: colors.textFaint }}><JunctionLine j={junction(r, next)} /></div>}
                </m.li>
              )
            })}
          </AnimatePresence>
        </ol>

        {removed.length > 0 && phase !== 'saved' && (
          <div data-order-removed style={{ marginTop: 14, fontSize: 13 }}>
            <div style={{ color: colors.textDim, marginBottom: 4 }}>{o.sacados(removed.length)}</div>
            {removed.map((id) => (
              <div key={id} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '3px 0' }}>
                <span style={{ ...clip, flex: 1, minWidth: 0, color: colors.textDim }}>{title(id)}</span>
                <Button small disabled={!editing} onClick={() => setDraft(putBack(draft, id))}>{o.volverAPoner}</Button>
              </div>
            ))}
          </div>
        )}
        {empty && phase === 'editing' && <Notice kind="warn" style={{ fontSize: 13, marginTop: 10 }}>{o.vacia}</Notice>}
      </div>

      <div style={{ padding: '0 32px 18px' }}>
        <AnimatePresence initial>
          <ActionBar data-order-bar key="bar">
            {failure && <ErrorBox {...failure} data-order-error style={{ flex: '1 0 100%' }} onRetry={() => void save()} />}
            {phase === 'saved' ? (
              <>
                <Notice kind="ok" role="status" data-order-saved className="pha-bar-text">{t.ordenGuardado(name, draft.order.length)}</Notice>
                <Button onClick={onClose}>{t.cerrar}</Button>
              </>
            ) : (
              <>
                <div className="pha-bar-text">
                  <div className="pha-bar-title" data-order-summary>{dirty ? `${o.cambios(movedCount(draft), removed.length)}. ${t.quedaCon(name, draft.order.length)}` : t.sinCambios}</div>
                  <div className="pha-bar-note">{t.avisoEscritura}</div>
                </div>
                <Button onClick={onClose} disabled={phase === 'saving'}>{dirty ? t.descartar : t.cerrar}</Button>
                <Button kind="primary" disabled={!dirty || repeats || empty || phase === 'saving'} onClick={() => void save()}>{phase === 'saving' ? t.guardando : t.guardarEnRekordbox}</Button>
              </>
            )}
          </ActionBar>
        </AnimatePresence>
      </div>
    </div>
  )
}
