// SETTINGS V1 - config form. `newOfficialLibraryPath` is persisted
// server-side to frontend/.local/pha-config.json (devserver/localConfig.ts)
// because the Subsonic download flow needs it. Kept deliberately plain - no cards, no
// icons, no decoration - this is a technical config form.
import { useEffect, useState, type ReactNode } from 'react'
import { colors, inputStyle, buttonPrimary, cardStyle, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import HealthCheckPanel from '../prepare/HealthCheckPanel'
import { apiTry } from '../api/client'
import { ConfigSaveSchema, LocalConfigSchema, SubsonicStatusSchema } from '../api/settingsSchemas'

interface SettingsState {
  newOfficialLibraryPath: string
}

const DEFAULTS: SettingsState = {
  newOfficialLibraryPath: '',
}

const rowStyle = { padding: '16px 18px', borderBottom: `1px solid ${colors.divider}` }
const labelStyle = { fontSize: 13, fontWeight: 700, marginBottom: 8 }
const hintStyle = { fontSize: 12, color: colors.textFaint, marginTop: 6, lineHeight: 1.5 }

function Field({ label, placeholder, hint, value, onChange, children }: { label: string; placeholder: string; hint: string; value: string; onChange: (v: string) => void; children?: ReactNode }) {
  return (
    <div style={rowStyle}>
      <div style={labelStyle}>{label}</div>
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} style={inputStyle} />
      <div style={hintStyle}>{hint}</div>
      {children}
    </div>
  )
}

export default function SettingsView() {
  const [settings, setSettings] = useState<SettingsState>(DEFAULTS)
  const [saved, setSaved] = useState(false)
  const [subsonicConfigured, setSubsonicConfigured] = useState<boolean | null>(null)

  useEffect(() => {
    void apiTry('/api/bandcamp-proxy/config', LocalConfigSchema).then((r) => {
      if (r.ok) setSettings((prev) => ({ ...prev, newOfficialLibraryPath: r.data.newOfficialLibraryPath }))
    })
    void apiTry('/api/bandcamp-proxy/subsonic/status', SubsonicStatusSchema).then((r) => setSubsonicConfigured(r.ok ? !!r.data.configured : false))
  }, [])

  function set<K extends keyof SettingsState>(key: K, value: string) {
    setSaved(false)
    setSettings((prev) => ({ ...prev, [key]: value }))
  }

  async function handleSave() {
    await apiTry('/api/bandcamp-proxy/config', ConfigSaveSchema, { method: 'POST', body: { newOfficialLibraryPath: settings.newOfficialLibraryPath } })
    setSaved(true)
  }

  return (
    <div style={pageContentStyle}>
      <SectionHeader title="Ajustes" />

      <div style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, overflow: 'hidden' }}>
        <Field
          label="Carpeta de la biblioteca"
          placeholder="D:\DJ Library"
          hint="Donde Descubrir guarda lo que descarga de tu colección de Bandcamp."
          value={settings.newOfficialLibraryPath}
          onChange={(v) => set('newOfficialLibraryPath', v)}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 10 }}>
            <button onClick={handleSave} style={buttonPrimary}>
              Guardar
            </button>
            {saved && <span style={{ fontSize: 12, color: colors.good }}>Guardado.</span>}
          </div>
        </Field>

        <div style={rowStyle}>
          <div style={labelStyle}>Credenciales de Subsonic (Bandcamp)</div>
          <div style={{ fontSize: 12, lineHeight: 1.5, color: subsonicConfigured ? colors.good : colors.warn }}>
            {subsonicConfigured === null && 'Revisando…'}
            {subsonicConfigured === true && '✓ Configuradas (se leen de frontend/.env.local)'}
            {subsonicConfigured === false && '✗ Sin configurar: copiá frontend/.env.local.example a frontend/.env.local y completá el usuario y la contraseña de Subsonic (Bandcamp → Fan Settings → Subsonic).'}
          </div>
        </div>
      </div>

      <HealthCheckPanel />
    </div>
  )
}
