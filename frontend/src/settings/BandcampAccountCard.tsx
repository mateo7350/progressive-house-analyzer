// Ajustes · «Cuenta de Bandcamp»: the Subsonic user and password, saved only on this computer (frontend/.env.local, by
// the server). The app is told whether there is an account, never what it is: the password is not shown again.
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { apiTry } from '../api/client'
import { SubsonicStatusSchema } from '../api/settingsSchemas'
import { Notice } from '../app/Notice'
import { colors, inputStyle } from '../app/theme'
import { Button } from '../app/ui/Button'
import { ErrorBox } from '../app/ui/ErrorBox'
import { T } from '../texts'
import SettingsCard from './SettingsCard'

export default function BandcampAccountCard() {
  const t = T.settings.bandcampAccount
  // null until the server says whether there is a saved account
  const [configured, setConfigured] = useState<boolean | null>(null)
  const [open, setOpen] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<{ what: string; still?: string; detail: string; retry: () => void } | null>(null)

  const load = useCallback((): void => {
    setError(null)
    void apiTry('/api/bandcamp-proxy/subsonic/status', SubsonicStatusSchema).then((r) => {
      if (r.ok) setConfigured(!!r.data.configured)
      else setError({ what: T.settings.bandcampAccount.noSePudoVer, detail: r.error.message, retry: load })
    })
  }, [])
  useEffect(load, [load])

  function close(): void {
    setOpen(false)
    setUsername('')
    setPassword('')
    setError(null)
  }

  const ready = username.trim() !== '' && password !== '' && !saving

  async function save(e?: FormEvent): Promise<void> {
    e?.preventDefault()
    if (!ready) return
    setSaving(true)
    setError(null)
    const r = await apiTry('/api/bandcamp-proxy/subsonic/account', SubsonicStatusSchema, { method: 'POST', body: { username, password } })
    setSaving(false)
    if (!r.ok || !r.data.configured) {
      setError({ what: t.noSePudoGuardar, still: t.quedoComoEstaba, detail: r.ok ? '' : r.error.message, retry: () => void save() })
      return
    }
    close()
    setConfigured(true)
  }

  const field = (label: string, value: string, onChange: (v: string) => void, type: 'text' | 'password') => (
    <label style={{ flex: '1 1 220px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12.5, fontWeight: 600 }}>
      {label}
      <input type={type} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={type === 'password' ? 'new-password' : 'off'} spellCheck={false} style={inputStyle} />
    </label>
  )

  return (
    <SettingsCard
      data-settings="account"
      title={t.cuentaDeBandcamp}
      hint={t.sirvePara}
      action={configured !== null && <Button onClick={() => (open ? close() : setOpen(true))}>{open ? t.cancelar : configured ? t.cambiar : t.conectar}</Button>}
    >
      {configured && !open && <Notice kind="ok" style={{ fontSize: 12.5, marginTop: 10 }}>{t.cuentaGuardada}</Notice>}
      {open && (
        <form className="pha-enter" onSubmit={(e) => void save(e)} style={{ marginTop: 14 }}>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            {field(t.usuario, username, setUsername, 'text')}
            {field(t.contrasena, password, setPassword, 'password')}
          </div>
          <div style={{ fontSize: 12.5, color: colors.textDim, lineHeight: 1.5, margin: '10px 0' }}>{t.estanEn}</div>
          <Button type="submit" disabled={!ready} kind="primary">{t.guardar}</Button>
        </form>
      )}
      {error && <ErrorBox what={error.what} still={error.still} detail={error.detail} onRetry={error.retry} style={{ marginTop: 10 }} />}
    </SettingsCard>
  )
}
