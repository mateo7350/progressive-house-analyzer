// Ajustes · «Empezar de cero»: empties what PHA remembers about the music, after keeping a copy, and can go back. The button
// only opens a window; nothing is emptied until the word is typed there. After either change the app is loaded again, so
// no screen keeps showing what is gone.
import { useEffect, useState, type FormEvent } from 'react'
import { AnimatePresence } from 'motion/react'
import { z } from 'zod'
import { apiTry, type ApiError } from '../api/client'
import { colors, inputStyle } from '../app/theme'
import { forgetProductionMemory } from '../mix-trainer/shared/production/storage'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { Dialog } from '../app/ui/Dialog'
import { ErrorBox } from '../app/ui/ErrorBox'
import { T } from '../texts'
import SettingsCard from './SettingsCard'

const BASE = '/api/rekordbox-review'
const StatusSchema = z.looseObject({ startedAt: z.string().nullable(), copy: z.string().nullable(), waiting: z.number() })
const StartedSchema = z.looseObject({ copy: z.string() })
const BackSchema = z.looseObject({ keptNow: z.string() })

type Status = z.infer<typeof StatusSchema>

const failureWords = (error: ApiError): string => error.serverMessage ?? error.detail

function StartDialog({ waiting, onClose }: { waiting: number; onClose: () => void }) {
  const t = T.settings.startOver
  const [word, setWord] = useState('')
  const [working, setWorking] = useState(false)
  const [copy, setCopy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const ready = word.trim().toUpperCase() === t.palabra

  async function start(e: FormEvent): Promise<void> {
    e.preventDefault()
    if (!ready || working) return
    setWorking(true)
    setError(null)
    const r = await apiTry(`${BASE}/start-over`, StartedSchema, { method: 'POST', body: { confirm: t.palabra } })
    setWorking(false)
    if (r.ok) {
      forgetProductionMemory() // what the two «Producción» games heard before; their records stay, like the other games'
      setCopy(r.data.copy)
    } else setError(failureWords(r.error))
  }

  if (copy) {
    return (
      <Dialog label={t.titulo} locked onClose={onClose}>
        <h2 style={{ margin: '0 0 12px', fontSize: 16 }}>{t.listoTitulo}</h2>
        <div data-start-over-done style={{ fontSize: 13, lineHeight: 1.6 }}>
          <p style={{ margin: '0 0 8px' }}>{t.copiaEn}</p>
          <p style={{ margin: '0 0 8px', overflowWrap: 'anywhere', userSelect: 'all' }}>{copy}</p>
          <p style={{ margin: '0 0 14px', color: colors.textDim }}>{t.comoVolver}</p>
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button kind="primary" onClick={() => window.location.reload()}>{t.recargar}</Button>
          </div>
        </div>
      </Dialog>
    )
  }
  return (
    <Dialog label={t.titulo} locked={working} onClose={onClose}>
      <h2 style={{ margin: '0 0 12px', fontSize: 16 }}>{t.titulo}</h2>
      <form data-start-over-dialog onSubmit={(e) => void start(e)} style={{ fontSize: 13, lineHeight: 1.6 }}>
        <p style={{ margin: '0 0 8px' }}>{t.seVacia}</p>
        <p style={{ margin: '0 0 8px' }}>{t.queda}</p>
        <p style={{ margin: '0 0 8px', color: colors.textDim }}>{t.enRekordbox}</p>
        {waiting > 0 && <Notice kind="warn" role="alert" style={{ margin: '0 0 8px' }}>{t.esperando(waiting)}</Notice>}
        <label style={{ display: 'block', margin: '12px 0' }}>
          {t.escribi(t.palabra)}
          <input value={word} onChange={(e) => setWord(e.target.value)} disabled={working} autoComplete="off" spellCheck={false}
            style={{ ...inputStyle, display: 'block', width: '100%', boxSizing: 'border-box', marginTop: 6 }} />
        </label>
        {working && <p role="status" style={{ margin: '0 0 10px', color: colors.textDim }}>{t.tarda}</p>}
        {error && <ErrorBox what={error} style={{ marginBottom: 10 }} />}
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <Button onClick={onClose} disabled={working}>{t.cancelar}</Button>
          <Button type="submit" kind="primary" disabled={!ready || working}>{working ? t.vaciando : t.vaciar}</Button>
        </div>
      </form>
    </Dialog>
  )
}

function BackDialog({ onClose }: { onClose: () => void }) {
  const t = T.settings.startOver
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function back(): Promise<void> {
    setWorking(true)
    setError(null)
    const r = await apiTry(`${BASE}/start-over-back`, BackSchema, { method: 'POST', body: { confirm: true } })
    if (r.ok) return window.location.reload()
    setWorking(false)
    setError(failureWords(r.error))
  }

  return (
    <Dialog label={t.volverTitulo} locked={working} onClose={onClose}>
      <h2 style={{ margin: '0 0 12px', fontSize: 16 }}>{t.volverTitulo}</h2>
      <div data-start-over-back style={{ fontSize: 13, lineHeight: 1.6 }}>
        <p style={{ margin: '0 0 14px' }}>{t.volverExplica}</p>
        {error && <ErrorBox what={error} style={{ marginBottom: 10 }} />}
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <Button onClick={onClose} disabled={working}>{t.cancelar}</Button>
          <Button kind="primary" onClick={() => void back()} disabled={working}>{working ? t.volviendo : t.volver}</Button>
        </div>
      </div>
    </Dialog>
  )
}

export default function StartOverCard() {
  const t = T.settings.startOver
  const [status, setStatus] = useState<Status | null>(null)
  const [open, setOpen] = useState<'start' | 'back' | null>(null)

  useEffect(() => {
    let cancelled = false
    void apiTry(`${BASE}/start-over-state`, StatusSchema).then((r) => { if (!cancelled && r.ok) setStatus(r.data) })
    return () => { cancelled = true }
  }, [open])

  const close = (): void => setOpen(null)
  return (
    <SettingsCard data-settings="start-over" title={t.titulo} hint={t.paraQue}
      action={<Button onClick={() => setOpen('start')} style={{ flexShrink: 0, whiteSpace: 'nowrap' }}>{t.abrir}</Button>}>
      {status?.startedAt && status.copy && (
        <div data-start-over-copy style={{ marginTop: 12, fontSize: 12.5, color: colors.textDim, lineHeight: 1.5 }}>
          <div style={{ overflowWrap: 'anywhere' }}>{t.empezaste(status.startedAt.slice(0, 16).replace('T', ' '), status.copy)}</div>
          <Button small style={{ marginTop: 8 }} onClick={() => setOpen('back')}>{t.abrirVolver}</Button>
        </div>
      )}
      <AnimatePresence>
        {open === 'start' && <StartDialog key="start" waiting={status?.waiting ?? 0} onClose={close} />}
        {open === 'back' && <BackDialog key="back" onClose={close} />}
      </AnimatePresence>
    </SettingsCard>
  )
}
