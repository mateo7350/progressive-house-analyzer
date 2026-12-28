// «Loops por color», a screen of its own: the colour playlists as the rule gives them, what enters and leaves each, who
// stays out and why, the person's own pins and exclusions, and one press that writes into Rekordbox
// (reviewApi.loopPlaylistsWrite: all-or-nothing, with a backup and read back, in Python).
// The rule and the write live in Python; this screen only shows them and sends back what the person decided.
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { AnimatePresence } from 'motion/react'
import { ChevronDown, ChevronLeft, ChevronUp } from 'lucide-react'
import { colors, dotEdge, REKORDBOX_COLOR_HEX } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { reviewApi } from '../prepare/reviewApi'
import type { LoopKey, LoopPlaylistsState, LoopWriteReport, PlaylistView } from '../api/reviewSchemas'
import { expectedLists, hasChanges, loopId, rowKind, trackLabel } from './loopPlaylistsLogic'
import { segmentsOf } from './playlistView'
import { writeFailure, type WriteFailure } from './writeFailure'
import { HarmonicStrip } from './trackBits'
import StatusMark from './StatusMark'
import type { StatusKind } from './playlistStatus'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import LoadingIndicator from '../app/LoadingIndicator'
import { Button } from '../app/ui/Button'
import { ActionBar } from '../app/ui/ActionBar'
import { ErrorBox } from '../app/ui/ErrorBox'
import { Folding } from '../app/ui/Folding'

/** The colour of each loop, by its key (the dot beside its name). */
const LOOP_COLOR: Record<string, string> = { 0: 'orange', 1: 'yellow', 2: 'aqua', 3: 'blue', 4: 'purple', 5: 'red', sin_armonia: 'green' }

type Planned = LoopWriteReport['playlists'][number]

export default function LoopPlaylistsPanel({ view, onClose, onWritten, onMarkSections }: {
  view: PlaylistView
  onClose: () => void
  /** Rekordbox was written: the screen reads it again */
  onWritten: () => void
  /** to Preparar, where the sections are marked */
  onMarkSections: () => void
}) {
  const t = T.library.loopPlaylistsPanel
  const b = T.library.biblio
  const [state, setState] = useState<LoopPlaylistsState | null>(null)
  const [plan, setPlan] = useState<LoopWriteReport | null>(null)
  const [open, setOpen] = useState<LoopKey | null>(null)
  const [showOut, setShowOut] = useState(false)
  const [busy, setBusy] = useState<'loading' | 'writing' | null>('loading')
  const [done, setDone] = useState(false)
  // from the press that writes until what Rekordbox holds has been read again
  const [writing, setWriting] = useState(false)
  const [failure, setFailure] = useState<(WriteFailure & { retry: () => void }) | null>(null)

  // the state, and what writing it would change (a look, nothing written)
  const load = useCallback(async () => {
    const fail = (res: { error: string; message: string }, title: string) =>
      setFailure({ ...writeFailure(res, title, b.loopsSinCambios), retry: () => void load() })
    setBusy('loading')
    setFailure(null)
    const res = await reviewApi.loopPlaylistsState()
    if (!res.ok) { fail(res, b.noSeLeyeronLoops); setBusy(null); return }
    setState(res.data)
    if (!res.data.outdated) { setPlan(null); setBusy(null); return }
    const dry = await reviewApi.loopPlaylistsWrite(expectedLists(res.data), true)
    if (dry.ok) setPlan(dry.data)
    else { setPlan(null); fail(dry, b.noSeMiro) }
    setBusy(null)
  }, [b.loopsSinCambios, b.noSeLeyeronLoops, b.noSeMiro])
  useEffect(() => { void load() }, [load])

  const decide = async (loop: LoopKey, contentId: string, action: 'pin' | 'exclude' | 'clear') => {
    setFailure(null)
    const res = await reviewApi.loopPlaylistsDecide(loop, contentId, action)
    if (!res.ok) { setFailure({ ...writeFailure(res, t.noSePudoGuardar, b.loopsSinCambios), retry: () => void decide(loop, contentId, action) }); return }
    setDone(false)
    await load()
  }

  const write = async () => {
    if (!state) return
    setWriting(true)
    setBusy('writing')
    setFailure(null)
    const res = await reviewApi.loopPlaylistsWrite(expectedLists(state), false)
    if (!res.ok) {
      setFailure({ ...writeFailure(res, b.noSeEscribieronLoops, b.loopsSinCambios), retry: () => void write() })
      setBusy(null)
      setWriting(false)
      return
    }
    await load() // first the new state: «Listo» never shows next to what is left to write
    setWriting(false)
    setDone(true)
    onWritten()
  }

  const plannedFor = (loop: LoopKey): Planned | undefined => plan?.playlists.find((p) => loopId(p.loop) === loopId(loop))
  const blocked = state?.notJudged.filter((x) => x.reason === 'bloqueado') ?? []
  const unread = state?.notJudged.filter((x) => x.reason !== 'bloqueado') ?? []
  const pendingSections = Math.max(0, ...(state?.playlists.map((p) => p.pendingSections) ?? []))
  const byHand = !!state && !state.outdated && !!state.changedByHand
  // one word at a time; none while what is on screen is being read again
  const standing: StatusKind | null = writing ? 'sync' : !state || busy === 'loading' || !(state.outdated || state.folderWritten) ? null : state.outdated || byHand ? 'pending' : 'ok'
  const added = plan?.playlists.reduce((n, p) => n + p.added, 0) ?? 0
  const removed = plan?.playlists.reduce((n, p) => n + p.removed, 0) ?? 0

  const line = (contentId: string, tag: string, note: ReactNode, action: ReactNode, attrs: Record<string, string>) => {
    const track = view.tracks[contentId]
    // the strip is what the rule judged: PHA's plan; dashed while Rekordbox has something else
    const planned = track?.planned ?? []
    const cues = planned.length ? planned : track?.cues ?? []
    const painted = (list: typeof cues) => list.map((c) => `${c.ms} ${c.color}`).join()
    const unwritten = planned.length > 0 && painted(planned) !== painted(track?.cues ?? [])
    return (
      <div key={`${tag}:${contentId}`} {...attrs} style={{ display: 'grid', gridTemplateColumns: '52px minmax(0,1fr) minmax(90px, 26%) 190px', gap: 12, alignItems: 'center', padding: '8px 0', borderTop: `1px solid ${colors.divider}`, fontSize: 13 }}>
        <span style={{ color: colors.textFaint, fontSize: 12 }}>{tag}</span>
        <span style={{ minWidth: 0 }}>
          <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={trackLabel(contentId, view.tracks)}>
            <b>{track?.title || trackLabel(contentId, view.tracks)}</b> <span style={{ color: colors.textFaint }}>{track ? artistLabel(track.artist) : ''}</span>
          </div>
          {note}
        </span>
        <span>{track && <HarmonicStrip segments={segmentsOf(cues, track.durationSeconds)} durationSeconds={track.durationSeconds} pending={unwritten} />}</span>
        <span style={{ textAlign: 'right' }}>{action}</span>
      </div>
    )
  }

  const changeText = (p: Planned | undefined): string => {
    if (!p) return ''
    if (p.status === 'edited_by_hand') return b.editadaAMano
    if (p.status === 'deleted_by_hand') return b.borradaAMano
    return [p.added > 0 ? b.entran(p.added) : '', p.removed > 0 ? b.salen(p.removed) : ''].filter(Boolean).join(', ')
  }

  const barNotes = plan ? [
    plan.folder === 'create' ? b.seCreaCarpeta : '',
    plan.playlists.some((p) => p.status === 'create') ? b.seCreanPlaylists(plan.playlists.filter((p) => p.status === 'create').map((p) => p.name).join(', ')) : '',
    ...plan.playlists.filter((p) => p.renamedFrom).map((p) => t.estadoRenombrar(p.renamedFrom ?? '', p.name)),
  ].filter(Boolean) : []

  return (
    <div data-loop-playlists style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <div style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: '28px 32px 16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 14, marginBottom: 14 }}>
          <Button kind="text" onClick={onClose} disabled={busy === 'writing'}><ChevronLeft size={16} aria-hidden />{b.titulo}</Button>
          <h1 style={{ fontSize: 22, fontWeight: 800, margin: 0 }}>{b.loops}</h1>
          {busy === 'loading' && <LoadingIndicator label={state ? b.actualizando : b.loopsCargando} />}
        </div>
        <p style={{ maxWidth: 620, margin: '0 0 14px', fontSize: 13, lineHeight: 1.6, color: colors.textDim }}>{b.loopsExplicacion}</p>

        {failure && !state && <ErrorBox {...failure} data-loop-error onRetry={failure.retry} />}
        {state && (
          <>
            <div data-loop-status style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap', marginBottom: 10, fontSize: 12, color: colors.textFaint }}>
              {standing && (
                <span data-loop-state={standing} style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, color: colors.text }}>
                  <StatusMark kind={standing} word={standing === 'sync' ? T.library.playlists.sincronizando : standing === 'ok' ? T.library.playlists.sincronizada : T.library.playlists.pendiente}>
                    {standing !== 'pending' ? null : state.outdated ? t.desactualizadas : T.library.playlists.loopsCambiadas}
                  </StatusMark>
                </span>
              )}
              {!state.folderWritten && <span>{t.nuncaEscritas}</span>}
              {state.writtenAt && <span>{t.ultimaEscritura(state.writtenAt.replace('T', ' '))}</span>}
            </div>
            {state.buildError && <ErrorBox what={t.falloElCalculo} detail={state.buildError} onRetry={() => void load()} data-loop-error style={{ marginBottom: 10 }} />}
            {blocked.length > 0 && <Notice kind="warn" data-loop-blocked style={{ fontSize: 13, marginBottom: 8 }}>{t.noEvaluadosBloqueados(blocked.length)}</Notice>}
            {unread.length > 0 && <Notice kind="warn" data-loop-unread style={{ fontSize: 13, marginBottom: 8 }}>{t.noEvaluados(unread.length)} {unread.map((x) => trackLabel(x.contentId, view.tracks)).join(' · ')}</Notice>}

            <div style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 14, background: colors.card }}>
              {state.playlists.filter((p) => p.loop !== 'sin_armonia' || p.entries.length > 0 || p.excluded.length > 0 || p.written).map((p, i) => {
                const isOpen = open !== null && loopId(open) === loopId(p.loop)
                const planned = plannedFor(p.loop)
                return (
                  <section key={loopId(p.loop)} style={{ borderTop: i ? `1px solid ${colors.divider}` : undefined }}>
                    <button type="button" data-loop-tab={loopId(p.loop)} aria-expanded={isOpen} onClick={() => { setOpen(isOpen ? null : p.loop); setShowOut(false) }}
                      style={{ display: 'grid', gridTemplateColumns: '14px 140px 90px minmax(0,1fr) 18px', gap: 14, alignItems: 'center', width: '100%', padding: '16px 18px', border: 0, background: 'transparent', color: colors.text, cursor: 'pointer', textAlign: 'left', fontSize: 13 }}>
                      <span aria-hidden style={{ width: 12, height: 12, borderRadius: '50%', boxShadow: dotEdge, background: REKORDBOX_COLOR_HEX[LOOP_COLOR[loopId(p.loop)] ?? ''] ?? colors.textFaint }} />
                      <b style={{ fontSize: 14 }}>{p.name}</b>
                      <span style={{ color: colors.textDim }}>{b.tracks(p.entries.length)}</span>
                      <b>{changeText(planned)}</b>
                      {isOpen ? <ChevronUp size={15} aria-hidden /> : <ChevronDown size={15} aria-hidden />}
                    </button>
                    <AnimatePresence initial={false}>{isOpen && (
                      <Folding key="rows">
                        <div data-loop-current={loopId(p.loop)} style={{ padding: '0 18px 14px 58px' }}>
                          {p.entries.map((e) => line(
                            e.contentId,
                            planned?.addedIds.includes(e.contentId) ? b.entra : '',
                            <>
                              {e.held
                                ? <Notice kind="warn" data-loop-held={e.held} style={{ fontSize: 12 }}>{e.held === 'secciones' ? t.seQuedaSinSecciones : t.seQuedaSinDatos}</Notice>
                                : <div style={{ color: colors.textFaint, fontSize: 12 }}>{t.cuadraturas(e.ownQuadratures, e.totalQuadratures)}{e.pinned && <b> · {t.fijado}</b>}</div>}
                              {e.warning && <Notice kind="warn" style={{ fontSize: 12 }}>{t.avisoFijado}: {e.warning.text}</Notice>}
                            </>,
                            rowKind(e, null) === 'pinned'
                              ? <Button kind="text" small onClick={() => void decide(p.loop, e.contentId, 'clear')}>{t.soltarFijado}</Button>
                              : <Button kind="text" small onClick={() => void decide(p.loop, e.contentId, 'exclude')}>{b.sacarlo}</Button>,
                            { 'data-loop-entry': e.contentId },
                          ))}
                          {planned?.removedIds.map((id) => line(id, b.sale, null, null, { 'data-loop-leaves': id }))}
                          {p.excluded.length > 0 && (
                            <div style={{ borderTop: `1px solid ${colors.divider}`, paddingTop: 8 }}>
                              <Button small onClick={() => setShowOut(!showOut)}>{showOut ? t.ocultarAfuera : `${t.mostrarAfuera} (${p.excluded.length})`}</Button>
                              {showOut && (
                                <div data-loop-excluded style={{ marginTop: 6, maxHeight: 340, overflowY: 'auto' }}>
                                  {p.excluded.map((x) => line(
                                    x.contentId, '', <div style={{ color: colors.textFaint, fontSize: 12 }}>{x.text}</div>,
                                    rowKind(null, x) === 'excluded-by-hand'
                                      ? <Button kind="text" small onClick={() => void decide(p.loop, x.contentId, 'clear')}>{t.volverALaRegla}</Button>
                                      : <Button kind="text" small onClick={() => void decide(p.loop, x.contentId, 'pin')}>{t.agregarIgual}</Button>,
                                    { 'data-loop-out': x.contentId },
                                  ))}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      </Folding>
                    )}</AnimatePresence>
                  </section>
                )
              })}
            </div>
            {pendingSections > 0 && (
              <p style={{ fontSize: 13, color: colors.textDim }}>
                {t.sinSecciones(pendingSections)}{' '}
                <Button kind="text" small onClick={onMarkSections} style={{ textDecoration: 'underline' }}>{b.marcarlas}</Button>
              </p>
            )}
          </>
        )}
      </div>

      <div style={{ padding: '0 32px 18px' }}>
        <AnimatePresence>
          {state && (state.outdated || done || failure) && (
            <ActionBar data-loop-bar key="bar">
              {failure && <ErrorBox {...failure} data-loop-error style={{ flex: '1 0 100%' }} onRetry={failure.retry} />}
              {state.outdated ? (
                <>
                  <div className="pha-bar-text" data-loop-confirm>
                    <div className="pha-bar-title">{!plan ? b.mirando : !hasChanges(plan) ? t.nada : added + removed > 0 ? b.resumenLoops(added, removed) : b.loopsSinEntradas}</div>
                    <div className="pha-bar-note">{[...barNotes, b.avisoEscritura].join(' ')}</div>
                  </div>
                  <Button kind="primary" disabled={busy !== null || !plan || !hasChanges(plan)} onClick={() => void write()}>
                    {busy === 'writing' ? b.actualizandoRekordbox : b.actualizarEnRekordbox}
                  </Button>
                </>
              ) : done ? (
                <>
                  <Notice kind="ok" role="status" data-loop-done className="pha-bar-text">{b.loopsListo}</Notice>
                  <Button onClick={() => setDone(false)}>{b.cerrar}</Button>
                </>
              ) : null}
            </ActionBar>
          )}
        </AnimatePresence>
      </div>
    </div>
  )
}
