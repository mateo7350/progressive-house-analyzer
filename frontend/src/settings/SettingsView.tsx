// SETTINGS V1 - config form. `newOfficialLibraryPath` is now REAL
// (persisted server-side to frontend/.local/pha-config.json via the local
// dev proxy - see devserver/localConfig.ts) because the Subsonic download
// flow needs it. Rekordbox DB path / cache path stay UI-only/mock for now,
// not needed by this turn's scope. Kept deliberately plain - no cards, no
// icons, no decoration - this is a technical config form.
import { useEffect, useState } from 'react'
import { colors, inputStyle, buttonPrimary, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'

interface SettingsState {
  newOfficialLibraryPath: string
  rekordboxDbPath: string
  cacheOutputPath: string
}

const DEFAULTS: SettingsState = {
  newOfficialLibraryPath: '',
  rekordboxDbPath: '%APPDATA%\\Pioneer\\rekordbox\\master.db',
  cacheOutputPath: '',
}

function Field({ label, placeholder, hint, value, onChange }: { label: string; placeholder: string; hint: string; value: string; onChange: (v: string) => void }) {
  return (
    <div style={{ marginBottom: 20, maxWidth: 520 }}>
      <div style={{ fontSize: 10.5, color: colors.textFaint, textTransform: 'uppercase', letterSpacing: 0.3, marginBottom: 6 }}>{label}</div>
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} style={inputStyle} />
      <div style={{ fontSize: 11, color: colors.textFaint, marginTop: 5 }}>{hint}</div>
    </div>
  )
}

export default function SettingsView() {
  const [settings, setSettings] = useState<SettingsState>(DEFAULTS)
  const [saved, setSaved] = useState(false)
  const [subsonicConfigured, setSubsonicConfigured] = useState<boolean | null>(null)

  useEffect(() => {
    fetch('/api/bandcamp-proxy/config')
      .then((r) => r.json())
      .then((cfg) => setSettings((prev) => ({ ...prev, newOfficialLibraryPath: cfg.newOfficialLibraryPath || '' })))
      .catch(() => {})
    fetch('/api/bandcamp-proxy/subsonic/status')
      .then((r) => r.json())
      .then((s) => setSubsonicConfigured(!!s.configured))
      .catch(() => setSubsonicConfigured(false))
  }, [])

  function set<K extends keyof SettingsState>(key: K, value: string) {
    setSaved(false)
    setSettings((prev) => ({ ...prev, [key]: value }))
  }

  async function handleSave() {
    await fetch('/api/bandcamp-proxy/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ newOfficialLibraryPath: settings.newOfficialLibraryPath }),
    }).catch(() => {})
    setSaved(true)
  }

  return (
    <div style={pageContentStyle}>
      <SectionHeader title="Settings" subtitle="New Official Library Path is persisted locally; other fields below are still mock" />

      <Field
        label="New Official Library Path"
        placeholder="D:\DJ Library"
        hint="Root folder for the new, clean library. Empty and separate from Old Library. Used by Discover's Subsonic download."
        value={settings.newOfficialLibraryPath}
        onChange={(v) => set('newOfficialLibraryPath', v)}
      />
      <Field
        label="Rekordbox DB Path"
        placeholder={DEFAULTS.rekordboxDbPath}
        hint="master.db location. Override only if Rekordbox is installed elsewhere. (Still mock.)"
        value={settings.rekordboxDbPath}
        onChange={(v) => set('rekordboxDbPath', v)}
      />
      <Field
        label="Cache / Output Path"
        placeholder="C:\PHA\cache"
        hint="Scratch space for PHA's own analysis artifacts. Safe to clear; regenerable. (Still mock.)"
        value={settings.cacheOutputPath}
        onChange={(v) => set('cacheOutputPath', v)}
      />

      <div style={{ marginBottom: 18, maxWidth: 520 }}>
        <div style={{ fontSize: 10.5, color: colors.textFaint, textTransform: 'uppercase', letterSpacing: 0.3, marginBottom: 6 }}>Bandcamp Subsonic credentials</div>
        <div style={{ fontSize: 12, color: subsonicConfigured ? colors.good : colors.warn }}>
          {subsonicConfigured === null && 'Checking...'}
          {subsonicConfigured === true && '✓ Configured (read server-side from frontend/.env.local)'}
          {subsonicConfigured === false && '✗ Not configured — copy frontend/.env.local.example to frontend/.env.local and fill in the Subsonic username/password from Bandcamp Fan Settings → Subsonic.'}
        </div>
      </div>

      <button onClick={handleSave} style={buttonPrimary}>
        Save
      </button>
      {saved && <span style={{ marginLeft: 12, fontSize: 12, color: colors.good }}>Saved.</span>}
    </div>
  )
}
