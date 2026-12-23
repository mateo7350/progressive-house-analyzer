// «Playlists de loops»: the seven colour playlists as the rule gives them, who stays out of each and why, the person's own pins and
// exclusions, and one confirmed write into Rekordbox (reviewApi.loopPlaylistsWrite: all-or-nothing, with a backup, in Python).
// The rule and the write live in Python; this screen only shows them and sends back what the person decided.
import { useCallback, useEffect, useMemo, useState } from 'react'
import { colors, buttonPrimary, buttonDisabled, buttonSecondary, buttonSmall } from '../app/theme'
import { reviewApi } from '../prepare/reviewApi'
import type { LoopKey, LoopPlaylistsState, LoopWriteReport, PlaylistView } from '../api/reviewSchemas'
import { expectedLists, hasChanges, loopId, rowKind, trackLabel, writeLine } from './loopPlaylistsLogic'
import { T } from '../texts'

type Phase = 'idle' | 'looking' | 'confirming' | 'writing' | 'done'

export default function LoopPlaylistsPanel({ view, onClose, onWritten }: {
  view: PlaylistView
  onClose: () => void
  /** Rekordbox was written: the screen reads it again */
  onWritten: () => void
}) {
  const t = T.library.loopPlaylistsPanel
  const [state, setState] = useState<LoopPlaylistsState | null>(null)
  const [loop, setLoop] = useState<LoopKey>(0)
  const [showOut, setShowOut] = useState(false)
  const [phase, setPhase] = useState<Phase>('idle')
  const [plan, setPlan] = useState<LoopWriteReport | null>(null)
  const [error, setError] = useState('')
  const [loadError, setLoadError] = useState('')

  const load = useCallback(async () => {
    const res = await reviewApi.loopPlaylistsState()
    if (!res.ok) { setLoadError(res.message || t.noSePudoLeer); return }
    setLoadError('')
    setState(res.data)
  }, [t.noSePudoLeer])
  useEffect(() => { void load() }, [load])

  const current = useMemo(() => state?.playlists.find((p) => p.loop === loop) ?? null, [state, loop])
  const busy = phase === 'looking' || phase === 'writing'

  const decide = async (contentId: string, action: 'pin' | 'exclude' | 'clear') => {
    setError('')
    const res = await reviewApi.loopPlaylistsDecide(loop, contentId, action)
    if (!res.ok) { setError(res.message || t.noSePudoGuardar); return }
    if (phase === 'done') setPhase('idle') // a new change after a finished write: the update button is needed again
    await load()
  }

  const look = async () => {
    if (!state) return
    setPhase('looking')
    setError('')
    const res = await reviewApi.loopPlaylistsWrite(expectedLists(state), true)
    if (!res.ok) { setError(res.message || t.noSePudoEscribir); setPhase('idle'); return }
    setPlan(res.data)
    setPhase('confirming')
  }

  const write = async () => {
    if (!state) return
    setPhase('writing')
    setError('')
    const res = await reviewApi.loopPlaylistsWrite(expectedLists(state), false)
    if (!res.ok) { setError(res.message || t.noSePudoEscribir); setPhase('confirming'); return }
    await load() // first the new state: «Listo» never shows next to «desactualizado»
    setPhase('done')
    setPlan(null)
    onWritten()
  }

  const label = (id: string) => trackLabel(id, view.tracks)
  const blocked = state?.notJudged.filter((x) => x.reason === 'bloqueado') ?? []
  const unread = state?.notJudged.filter((x) => x.reason !== 'bloqueado') ?? []

  return (
    <div data-loop-playlists style={{ flex: 1, minWidth: 0, border: `1px solid ${colors.cardBorder}`, borderRadius: 14, background: colors.bg, padding: '14px 16px' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, marginBottom: 4 }}>
        <div style={{ fontSize: 15, fontWeight: 700, flex: 1 }}>{t.titulo}</div>
        <button style={buttonSecondary} onClick={onClose} disabled={busy}>{t.cerrar}</button>
      </div>
      <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 12 }}>{t.explicacion}</div>
      {loadError && <div role="alert" data-loop-error style={{ fontSize: 12, color: colors.danger, marginBottom: 8 }}>{loadError}</div>}
      {error && <div role="alert" data-loop-error style={{ fontSize: 12, color: colors.danger, marginBottom: 8 }}>{error}</div>}
      {!state && !loadError && <div style={{ fontSize: 12, color: colors.textDim }}>{t.cargando}</div>}

      {state && (
        <>
          <div data-loop-status style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap', marginBottom: 10, fontSize: 12 }}>
            <span style={{ color: state.outdated ? colors.warn : colors.good }}>{state.outdated ? t.desactualizadas : t.alDia}</span>
            {!state.folderWritten && <span style={{ color: colors.textDim }}>{t.nuncaEscritas}</span>}
            {state.writtenAt && <span style={{ color: colors.textDim }}>{t.ultimaEscritura(state.writtenAt.replace('T', ' '))}</span>}
            {state.outdated && phase === 'idle' && <button style={buttonPrimary} onClick={() => void look()}>{t.actualizar}</button>}
            {phase === 'looking' && <span style={{ color: colors.textDim }}>{t.mirando}</span>}
            {phase === 'done' && <span role="status" data-loop-done style={{ color: colors.good }}>{t.listo}</span>}
          </div>
          {state.buildError && <div role="alert" data-loop-error style={{ fontSize: 12, color: colors.danger, marginBottom: 8 }}>{t.falloElCalculo} {state.buildError}</div>}
          {blocked.length > 0 && <div data-loop-blocked style={{ fontSize: 12, color: colors.warn, marginBottom: 8 }}>{t.noEvaluadosBloqueados(blocked.length)}</div>}
          {unread.length > 0 && <div data-loop-unread style={{ fontSize: 12, color: colors.warn, marginBottom: 8 }}>{t.noEvaluados(unread.length)} {unread.map((x) => label(x.contentId)).join(' · ')}</div>}

          {(phase === 'confirming' || phase === 'writing') && plan && (
            <div role="dialog" aria-label={t.confirmarTitulo} data-loop-confirm style={{ marginBottom: 12, border: `1px solid ${colors.cardBorderHover}`, borderRadius: 10, padding: '12px 14px', background: colors.card }}>
              <div style={{ fontWeight: 700, marginBottom: 6 }}>{t.confirmarTitulo}</div>
              <div style={{ fontSize: 12, marginBottom: 6 }}>{plan.folder === 'create' ? t.carpetaNueva : t.carpetaExistente}</div>
              {plan.playlists.map((p) => (
                <div key={loopId(p.loop)} style={{ fontSize: 12, marginBottom: 4 }}>
                  {writeLine(p)}
                  {p.removedTitles.length > 0 && (
                    <div style={{ color: colors.warn, marginLeft: 12 }}>{t.salen} {p.removedTitles.join(' · ')}</div>
                  )}
                </div>
              ))}
              <div style={{ fontSize: 12, color: colors.textDim, margin: '8px 0 10px' }}>{hasChanges(plan) ? t.confirmarAviso : t.nada}</div>
              <div style={{ display: 'flex', gap: 10 }}>
                {hasChanges(plan) && (
                  <button style={phase === 'writing' ? buttonDisabled : buttonPrimary} disabled={phase === 'writing'} onClick={() => void write()}>{phase === 'writing' ? t.escribiendo : t.siActualizar}</button>
                )}
                <button style={buttonSecondary} disabled={phase === 'writing'} onClick={() => { setPhase('idle'); setPlan(null) }}>{t.volver}</button>
              </div>
            </div>
          )}

          <div role="tablist" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
            {state.playlists.map((p) => (
              <button key={loopId(p.loop)} role="tab" aria-selected={p.loop === loop} data-loop-tab={loopId(p.loop)}
                style={p.loop === loop ? { ...buttonSmall, background: colors.accent, color: colors.accentText } : buttonSmall}
                onClick={() => { setLoop(p.loop); setShowOut(false) }}>
                {p.name} · {p.entries.length}{p.outdated ? ' •' : ''}
              </button>
            ))}
          </div>

          {current && (
            <div data-loop-current>
              <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 6 }}>
                {t.entran(current.entries.length)}
                {current.pendingSections > 0 && <> {t.sinSecciones(current.pendingSections)}</>}
              </div>
              <div style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 8, maxHeight: 320, overflowY: 'auto' }}>
                {current.entries.map((e) => (
                  <div key={e.contentId} data-loop-entry={e.contentId} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '6px 10px', fontSize: 12, borderBottom: `1px solid ${colors.rowDivider}` }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label(e.contentId)}</div>
                      {e.held
                        ? <div data-loop-held={e.held} style={{ color: colors.warn, fontSize: 11 }}>{e.held === 'secciones' ? t.seQuedaSinSecciones : t.seQuedaSinDatos}</div>
                        : (
                          <div style={{ color: colors.textFaint, fontSize: 11 }}>
                            {t.cuadraturas(e.ownQuadratures, e.totalQuadratures)}
                            {e.pinned && <span style={{ color: colors.accentHover }}> · {t.fijado}</span>}
                          </div>
                        )}
                      {e.warning && <div style={{ color: colors.warn, fontSize: 11 }}>{t.avisoFijado}: {e.warning.text}</div>}
                    </div>
                    {rowKind(e, null) === 'pinned'
                      ? <button style={buttonSmall} onClick={() => void decide(e.contentId, 'clear')}>{t.soltarFijado}</button>
                      : <button style={buttonSmall} onClick={() => void decide(e.contentId, 'exclude')}>{t.sacar}</button>}
                  </div>
                ))}
              </div>

              <div style={{ marginTop: 10 }}>
                <button style={buttonSmall} onClick={() => setShowOut(!showOut)}>
                  {showOut ? t.ocultarAfuera : `${t.mostrarAfuera} (${current.excluded.length})`}
                </button>
                {showOut && (
                  <div data-loop-excluded style={{ marginTop: 6, border: `1px solid ${colors.cardBorder}`, borderRadius: 8, maxHeight: 320, overflowY: 'auto' }}>
                    {current.excluded.map((x) => (
                      <div key={x.contentId} data-loop-out={x.contentId} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '6px 10px', fontSize: 12, borderBottom: `1px solid ${colors.rowDivider}` }}>
                        <div style={{ flex: 1, minWidth: 0 }}>
                          <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label(x.contentId)}</div>
                          <div style={{ color: colors.textFaint, fontSize: 11 }}>{x.text}</div>
                        </div>
                        {rowKind(null, x) === 'excluded-by-hand'
                          ? <button style={buttonSmall} onClick={() => void decide(x.contentId, 'clear')}>{t.volverALaRegla}</button>
                          : <button style={buttonSmall} onClick={() => void decide(x.contentId, 'pin')}>{t.agregarIgual}</button>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
