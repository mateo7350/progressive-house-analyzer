// SETTINGS V1 - config form. `newOfficialLibraryPath` is persisted
// server-side to frontend/.local/pha-config.json (devserver/localConfig.ts)
// because the Subsonic download flow needs it. Kept deliberately plain - no cards, no
// icons, no decoration - this is a technical config form.
import { useEffect, useState } from 'react'
import { colors, inputStyle, buttonPrimary, cardStyle, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import HealthCheckPanel from '../prepare/HealthCheckPanel'
import LibraryBackfillPanel from './LibraryBackfillPanel'
import { apiTry } from '../api/client'
import { ConfigSaveSchema, LocalConfigSchema, PlaylistFoldersSchema, RealPlaylistsSchema, SubsonicStatusSchema } from '../api/settingsSchemas'

interface SettingsState {
  newOfficialLibraryPath: string
}

const DEFAULTS: SettingsState = {
  newOfficialLibraryPath: '',
}

const rowStyle = { padding: '16px 18px', borderBottom: `1px solid ${colors.divider}` }
const labelStyle = { fontSize: 13, fontWeight: 700, marginBottom: 8 }
const hintStyle = { fontSize: 12, color: colors.textFaint, marginTop: 6, lineHeight: 1.5 }

function Field({ label, placeholder, hint, value, onChange }: { label: string; placeholder: string; hint: string; value: string; onChange: (v: string) => void }) {
  return (
    <div style={rowStyle}>
      <div style={labelStyle}>{label}</div>
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} style={inputStyle} />
      <div style={hintStyle}>{hint}</div>
    </div>
  )
}

// ---- Rekordbox target playlist (2026-10-07, Discover "Fase 1" point 3) ----
// Where a Discover import's track is MEANT to end up, once the (not yet implemented) "Enviar a Rekordbox" batch
// sender exists. Saving here only writes frontend/.local/pha-config.json (via devserver/localConfig.ts) - it
// NEVER creates a playlist or touches Rekordbox. The folder list is read-only from the real master.db (same
// "needs Rekordbox closed" gate as every other bulk Rekordbox read in this app).
interface PlaylistFolder {
  id: string
  name: string
}

const NEW_PLAYLIST_OPTION = '__new__'

interface RealPlaylist {
  id: string
  name: string
  folderId: string | null
  folderName: string | null
}

// 2026-10-07 (Discover "Fase 2" point 1): ONE playlist picker, the real Rekordbox one - no more separate
// "Download Playlist" (.m3u8) section on screen (the files themselves are untouched, see downloadPlaylists.ts;
// nothing here deletes them). Lists real playlists/folders from master.db (read-only - works whether Rekordbox
// is open or closed, same as every other read in this file; `available`/`rekordboxOpen` below just reflect what
// the bulk scan itself reports) plus a free-text option for a brand-new name. An explicit "Guardar" button -
// never autosave - matches the rest of this screen.
function RekordboxTargetPlaylistSection() {
  const [folderName, setFolderName] = useState<string>('') // '' = root
  const [playlistChoice, setPlaylistChoice] = useState<string>(NEW_PLAYLIST_OPTION)
  const [newPlaylistName, setNewPlaylistName] = useState('')
  const [folders, setFolders] = useState<PlaylistFolder[] | null>(null)
  const [playlists, setPlaylists] = useState<RealPlaylist[] | null>(null)
  const [rekordboxOpen, setRekordboxOpen] = useState(false)
  const [loadError, setLoadError] = useState(false)
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    void apiTry('/api/bandcamp-proxy/config', LocalConfigSchema).then((r) => {
      if (!r.ok) return
      const savedFolder = r.data.rekordboxTargetFolderName
      const savedPlaylist = r.data.rekordboxTargetPlaylistName
      setFolderName(savedFolder)
      if (savedPlaylist) {
        setPlaylistChoice(savedPlaylist)
        setNewPlaylistName(savedPlaylist)
      }
    })
    void apiTry('/api/rekordbox-review/playlist-folders', PlaylistFoldersSchema).then((r) => {
      if (!r.ok) { setLoadError(true); return }
      setRekordboxOpen(r.data.rekordboxOpen)
      setFolders(r.data.available ? r.data.folders : null)
    })
    void apiTry('/api/rekordbox-review/playlists', RealPlaylistsSchema).then((r) => {
      if (!r.ok) { setLoadError(true); return }
      setPlaylists(r.data.available ? r.data.playlists : null)
    })
  }, [])

  const playlistsInFolder = (playlists ?? []).filter((p) => (folderName ? p.folderName === folderName : p.folderId === null))

  async function handleSave() {
    const name = playlistChoice === NEW_PLAYLIST_OPTION ? newPlaylistName.trim() : playlistChoice
    setSaving(true)
    setSaved(false)
    await apiTry('/api/bandcamp-proxy/config', ConfigSaveSchema, { method: 'POST', body: { rekordboxTargetPlaylistName: name, rekordboxTargetFolderName: folderName || null } })
    setSaving(false)
    setSaved(true)
  }

  return (
    <div style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, overflow: 'hidden', marginTop: 20 }}>
      <div style={{ padding: '14px 18px', borderBottom: `1px solid ${colors.divider}`, fontSize: 15, fontWeight: 700 }}>Playlist de Rekordbox</div>

      {rekordboxOpen && <div style={{ margin: '12px 18px 0', fontSize: 12, color: colors.textDim }}>Rekordbox está abierto - igual se puede leer la lista de playlists/carpetas.</div>}
      {loadError && <div style={{ margin: '12px 18px 0', fontSize: 12, color: colors.danger }}>No pude leer las playlists/carpetas de Rekordbox.</div>}

      <div style={rowStyle}>
        <div style={labelStyle}>Carpeta</div>
        <select
          value={folderName}
          onChange={(e) => {
            setFolderName(e.target.value)
            setPlaylistChoice(NEW_PLAYLIST_OPTION)
          }}
          style={inputStyle}
        >
          <option value="">Raíz (sin carpeta)</option>
          {(folders ?? []).map((f) => (
            <option key={f.id} value={f.name}>
              {f.name}
            </option>
          ))}
        </select>
        <div style={hintStyle}>Carpeta existente de Rekordbox (ej. "Todo") - la playlist destino vive adentro, o en la raíz.</div>
      </div>

      <div style={rowStyle}>
        <div style={labelStyle}>Playlist</div>
        <select value={playlistChoice} onChange={(e) => setPlaylistChoice(e.target.value)} style={inputStyle}>
          <option value={NEW_PLAYLIST_OPTION}>— Escribir un nombre nuevo —</option>
          {playlistsInFolder.map((p) => (
            <option key={p.id} value={p.name}>
              {p.name}
            </option>
          ))}
        </select>
        {playlistChoice === NEW_PLAYLIST_OPTION && (
          <input
            value={newPlaylistName}
            onChange={(e) => setNewPlaylistName(e.target.value)}
            placeholder="p. ej. PHA Nuevos"
            style={{ ...inputStyle, marginTop: 8 }}
          />
        )}
        <div style={hintStyle}>
          Esta es la playlist donde Discover guarda cada import, y donde "Enviar a Rekordbox" la reusa o la crea. Nada se crea en Rekordbox guardando esto - recién al enviar un tema.
        </div>
      </div>

      <div style={{ padding: '0 18px 16px', display: 'flex', alignItems: 'center', gap: 12 }}>
        <button onClick={() => void handleSave()} style={buttonPrimary} disabled={saving}>
          {saving ? 'Guardando…' : 'Guardar'}
        </button>
        {saved && <span style={{ fontSize: 12, color: colors.good }}>Guardado.</span>}
      </div>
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
          label="Carpeta de la biblioteca nueva"
          placeholder="D:\DJ Library"
          hint="Donde Descubrir guarda lo que descarga de tu colección de Bandcamp. Es una carpeta aparte de la biblioteca vieja."
          value={settings.newOfficialLibraryPath}
          onChange={(v) => set('newOfficialLibraryPath', v)}
        />

        <div style={rowStyle}>
          <div style={labelStyle}>Credenciales de Subsonic (Bandcamp)</div>
          <div style={{ fontSize: 12, lineHeight: 1.5, color: subsonicConfigured ? colors.good : colors.warn }}>
            {subsonicConfigured === null && 'Revisando…'}
            {subsonicConfigured === true && '✓ Configuradas (se leen de frontend/.env.local)'}
            {subsonicConfigured === false && '✗ Sin configurar: copiá frontend/.env.local.example a frontend/.env.local y completá el usuario y la contraseña de Subsonic (Bandcamp → Fan Settings → Subsonic).'}
          </div>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', alignItems: 'center', gap: 12 }}>
          <button onClick={handleSave} style={buttonPrimary}>
            Guardar
          </button>
          {saved && <span style={{ fontSize: 12, color: colors.good }}>Guardado.</span>}
        </div>
      </div>

      {/* 2026-10-07 (Discover "Fase 2" point 1): DownloadPlaylistSection (.m3u8 "tandas") removed from the
          screen - one playlist now, the real Rekordbox one, below. The component and its .m3u8 files are
          untouched (playlists_readonly.py still reads them as a fallback - see assign_groups). */}
      <RekordboxTargetPlaylistSection />
      <LibraryBackfillPanel />
      <HealthCheckPanel />
    </div>
  )
}
