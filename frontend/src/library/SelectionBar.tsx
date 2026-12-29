// What can be done with the chosen tracks: add them to a playlist, start a new one with them, send the imported ones to
// Rekordbox, or take them out. Adding says first what will be written, in this same bar, and one press writes it
// (reviewApi.playlistAdd: all-or-nothing, with a backup, read back in Python).
import { useMemo, useState } from 'react'
import { colors, dotEdge, REKORDBOX_COLOR_HEX } from '../app/theme'
import { reviewApi } from '../prepare/reviewApi'
import { colourWord } from '../prepare/writeScreenLogic'
import { apiFetchJson } from '../api/client'
import { SendPlanSchema, SendReportSchema, type SendAction } from '../api/phaSchemas'
import type { PlaylistView } from '../api/reviewSchemas'
import { addable, playlistTargets } from './addToPlaylistLogic'
import { loopsIds } from './playlistView'
import { writeFailure, type WriteFailure } from './writeFailure'
import { writingRekordbox } from '../app/rekordboxWrites'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { Menu } from '../app/ui/Menu'
import { ActionBar } from '../app/ui/ActionBar'
import { ErrorBox } from '../app/ui/ErrorBox'

type Step =
  | { at: 'choose' }
  | { at: 'add'; targetId: string; saving: boolean }
  | { at: 'added'; playlist: string }
  | { at: 'sending'; plan: SendAction[] | null; applying: boolean }
  | { at: 'sent'; report: Record<string, unknown> }

export default function SelectionBar({ count, contentIds, removableKeys, sendIds, view, onNewWith, onRemove, onClear, onWritten, onSent }: {
  count: number
  /** the chosen tracks that are in Rekordbox, in the order they were chosen */
  contentIds: string[]
  removableKeys: string[]
  /** imports not sent to Rekordbox yet (registry ids) */
  sendIds: string[]
  view: PlaylistView | null
  onNewWith: () => void
  onRemove: (keys: string[]) => void
  onClear: () => void
  /** Rekordbox was written: the screen reads it again */
  onWritten: () => void
  onSent: () => void
}) {
  const t = T.library.biblio
  const [step, setStep] = useState<Step>({ at: 'choose' })
  const [failure, setFailure] = useState<WriteFailure | null>(null)
  // each step replaces the buttons of the one before: the keyboard goes on from the new ones (never from the one that
  // writes, so that a key pressed twice writes nothing)
  const [wentBack, setWentBack] = useState(false)
  const back = () => { setFailure(null); setWentBack(true); setStep({ at: 'choose' }) }
  // «Loops» is filled by PHA only: not a destination
  const targets = useMemo(() => (view ? playlistTargets(view.tree, loopsIds(view)) : []), [view])
  const target = step.at === 'add' ? targets.find((x) => x.id === step.targetId) : undefined
  const toAdd = addable(contentIds, target)
  const notInRekordbox = count - contentIds.length

  const add = async () => {
    if (!target || step.at !== 'add') return
    setStep({ ...step, saving: true })
    setFailure(null)
    const res = await reviewApi.playlistAdd(target.id, toAdd, target.contentIds)
    if (!res.ok) {
      setFailure(writeFailure(res, t.noSeAgrego, t.noSeCambio))
      setStep({ at: 'add', targetId: target.id, saving: false })
      return
    }
    setStep({ at: 'added', playlist: target.label })
    onWritten()
  }

  const send = async (apply: boolean) => {
    setFailure(null)
    setStep((s) => ({ at: 'sending', plan: s.at === 'sending' ? s.plan : null, applying: apply }))
    const body = { registryTrackIds: sendIds, ...(apply ? { apply: true } : {}) }
    try {
      const asked = apiFetchJson('/api/tracks/send-to-rekordbox', { method: 'POST', body })
      const res = await (apply ? writingRekordbox(asked) : asked)
      if (!apply) {
        const plan = SendPlanSchema.parse(res.json ?? {})
        if (!res.ok) throw new SendRefused(plan.error ?? `HTTP_${res.status}`, plan.message ?? '')
        setStep({ at: 'sending', plan: plan.actions, applying: false })
        return
      }
      const report = SendReportSchema.parse(res.json ?? {})
      if (!res.ok && res.status !== 207) throw new SendRefused(report.error ?? `HTTP_${res.status}`, report.message ?? '')
      setStep({ at: 'sent', report })
      onSent()
    } catch (err) {
      setFailure(writeFailure(err instanceof SendRefused ? err : { error: 'INTERNAL', message: String(err) }, t.noSeEnvio, t.noSeCambio))
      setStep((s) => (s.at === 'sending' ? { ...s, applying: false } : s))
    }
  }

  return (
    <ActionBar data-selection-bar aria-live="polite" role="region" aria-label={t.elegidos(count)}>
      {failure && (
        <ErrorBox {...failure} data-selection-error style={{ flex: '1 0 100%' }}
          onRetry={() => void (step.at === 'add' ? add() : send(step.at === 'sending' && step.plan !== null))} />
      )}
      {step.at === 'choose' && (
        <>
          <b style={{ fontSize: 14 }}>{t.elegidos(count)}</b>
          <span style={{ flex: 1 }} />
          {view && (
            <Menu label={t.agregarA} trigger={t.agregarA} kind="primary" up autoFocus={wentBack} disabled={contentIds.length === 0}
              items={targets.map((x) => ({ id: x.id, label: x.label, count: x.contentIds.length, onSelect: () => { setFailure(null); setStep({ at: 'add', targetId: x.id, saving: false }) } }))} />
          )}
          {view && <Button onClick={onNewWith} disabled={contentIds.length === 0}>{t.nuevaConEstos}</Button>}
          {sendIds.length > 0 && <Button onClick={() => void send(false)}>{t.enviar(sendIds.length)}</Button>}
          <Button disabled={removableKeys.length === 0} onClick={() => onRemove(removableKeys)}>{t.sacar}</Button>
          <Button kind="text" onClick={onClear}>{t.cancelar}</Button>
          {contentIds.length === 0 && <div style={{ flex: '1 0 100%', fontSize: 12, color: colors.textDim }}>{t.ninguno}</div>}
        </>
      )}
      {step.at === 'add' && target && (
        <>
          <div className="pha-bar-text" data-add-confirm>
            <div className="pha-bar-title">{toAdd.length ? t.seAgregan(toAdd.length, target.label) : t.todosEstaban(target.label)}</div>
            <div className="pha-bar-note">
              {toAdd.length > 0 && contentIds.length > toAdd.length ? `${t.yaEstaban(contentIds.length - toAdd.length, target.label)} ` : ''}
              {notInRekordbox > 0 ? `${t.sinRekordbox(notInRekordbox)} ` : ''}
              {toAdd.length > 0 ? t.avisoEscritura : ''}
            </div>
          </div>
          <Button autoFocus disabled={step.saving} onClick={back}>{t.volver}</Button>
          <Button kind="primary" disabled={step.saving || toAdd.length === 0} onClick={() => void add()}>{step.saving ? t.agregando : t.agregarEnRekordbox}</Button>
        </>
      )}
      {step.at === 'added' && (
        <>
          <Notice kind="ok" role="status" data-add-saved className="pha-bar-text">{t.agregadoA(step.playlist)}</Notice>
          <Button autoFocus onClick={onClear}>{t.cerrar}</Button>
        </>
      )}
      {step.at === 'sending' && (
        <>
          <div className="pha-bar-text" data-send-preview>
            <div className="pha-bar-title">{step.plan ? t.seEnvian(step.plan.length) : t.mirandoEnvio}</div>
            {step.plan && (
              <div style={{ maxHeight: 180, overflowY: 'auto', fontSize: 12, margin: '6px 0' }}>
                {step.plan.map((a) => (
                  <div key={a.registry_track_id} style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '3px 0' }} title={a.audio_path}>
                    <b>{a.title}</b>
                    <span>{a.rating ? '★'.repeat(a.rating) : ''}</span>
                    {a.color && <span title={colourWord(a.color)} style={{ width: 9, height: 9, borderRadius: '50%', boxShadow: dotEdge, background: REKORDBOX_COLOR_HEX[a.color] ?? colors.textFaint }} />}
                    <span style={{ color: colors.textDim }}>{a.playlist ?? T.library.destinationPicker.noPlaylist}</span>
                  </div>
                ))}
              </div>
            )}
            {step.plan && <div className="pha-bar-note">{t.avisoEscritura}</div>}
          </div>
          <Button autoFocus disabled={step.applying} onClick={back}>{t.volver}</Button>
          {step.plan && <Button kind="primary" disabled={step.applying} onClick={() => void send(true)}>{step.applying ? t.enviando : t.enviarEnRekordbox}</Button>}
        </>
      )}
      {step.at === 'sent' && (
        <>
          <Notice kind={hasRegistryErrors(step.report) ? 'warn' : 'ok'} role="status" data-send-done className="pha-bar-text">
            {hasRegistryErrors(step.report) ? t.enviadoConAvisos : t.enviados}
          </Notice>
          <Button kind="text" onClick={() => { void navigator.clipboard.writeText(JSON.stringify(step.report, null, 2)) }}>{T.app.errorBox.copiarDetalle}</Button>
          <Button autoFocus onClick={onClear}>{t.cerrar}</Button>
        </>
      )}
    </ActionBar>
  )
}

class SendRefused extends Error {
  constructor(readonly error: string, message: string) { super(message) }
}

const hasRegistryErrors = (report: Record<string, unknown>): boolean => !!(report.registry_update_errors as unknown[] | undefined)?.length
