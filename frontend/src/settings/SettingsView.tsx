// SETTINGS V1 - config form. `newOfficialLibraryPath` is persisted
// server-side to frontend/.local/pha-config.json (devserver/localConfig.ts)
// because the Subsonic download flow needs it. Kept deliberately plain - no cards, no
// icons, no decoration - this is a technical config form.
import { useEffect, useState, type ReactNode } from 'react'
import { CheckCircle2, TriangleAlert } from 'lucide-react'
import { colors, inputStyle, cardStyle, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import { FOLDER_SAVED } from '../app/coveredScreen'
import HealthCheckPanel from '../prepare/HealthCheckPanel'
import { Notice } from '../app/Notice'
import AppearanceSetting from './AppearanceSetting'
import { apiTry } from '../api/client'
import { ConfigSaveSchema, LocalConfigSchema, SubsonicStatusSchema } from '../api/settingsSchemas'
import { T } from '../texts'
import { Button } from '../app/ui/Button'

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
  // null until what was saved arrives or the person types: whatever they typed wins over what arrives later
  const [folder, setFolder] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [subsonicConfigured, setSubsonicConfigured] = useState<boolean | null>(null)

  useEffect(() => {
    void apiTry('/api/bandcamp-proxy/config', LocalConfigSchema).then((r) => {
      if (r.ok) setFolder((typed) => typed ?? r.data.newOfficialLibraryPath)
    })
    void apiTry('/api/bandcamp-proxy/subsonic/status', SubsonicStatusSchema).then((r) => setSubsonicConfigured(r.ok ? !!r.data.configured : false))
  }, [])

  function type(value: string) {
    setSaved(false)
    setFolder(value)
  }

  async function handleSave() {
    await apiTry('/api/bandcamp-proxy/config', ConfigSaveSchema, { method: 'POST', body: { newOfficialLibraryPath: folder } })
    setSaved(true)
    window.dispatchEvent(new Event(FOLDER_SAVED))
  }

  return (
    <div style={pageContentStyle}>
      <SectionHeader title={T.settings.settingsView.ajustes} />

      <AppearanceSetting />

      <div style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, overflow: 'hidden' }}>
        <Field
          label={T.settings.settingsView.carpetaDeLaBiblioteca}
          placeholder={T.settings.settingsView.dDjLibrary}
          hint={T.settings.settingsView.dondeDescubrirGuardaLoQue}
          value={folder ?? ''}
          onChange={type}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 10 }}>
            {/* with nothing loaded or typed, saving would erase the saved folder */}
            <Button onClick={handleSave} disabled={folder === null} kind="primary">
              {T.settings.settingsView.guardar}
            </Button>
            {saved && <Notice kind="ok" style={{ fontSize: 12 }}>{T.settings.settingsView.guardado}</Notice>}
          </div>
        </Field>

        <div style={rowStyle}>
          <div style={labelStyle}>{T.settings.settingsView.credencialesDeSubsonicBandcamp}</div>
          <div style={{ fontSize: 12, lineHeight: 1.5, color: colors.text }}>
            {subsonicConfigured === null && T.settings.settingsView.revisando}
            {subsonicConfigured === true && <span style={{ display: 'flex', gap: 6, alignItems: 'flex-start' }}><CheckCircle2 size={14} style={{ flex: 'none', marginTop: 2 }} aria-hidden />{T.settings.settingsView.configuradasSeLeenDeFrontend}</span>}
            {subsonicConfigured === false && <span style={{ display: 'flex', gap: 6, alignItems: 'flex-start' }}><TriangleAlert size={14} style={{ flex: 'none', marginTop: 2 }} aria-hidden />{T.settings.settingsView.sinConfigurarCopiaFrontendEnv}</span>}
          </div>
        </div>
      </div>

      <HealthCheckPanel />
    </div>
  )
}
