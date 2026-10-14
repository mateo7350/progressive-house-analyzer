// SETTINGS V1 - config form. `newOfficialLibraryPath` is now REAL
// (persisted server-side to frontend/.local/pha-config.json via the local
// dev proxy - see devserver/localConfig.ts) because the Subsonic download
// flow needs it. Rekordbox DB path / cache path stay UI-only/mock for now,
// not needed by this turn's scope. Kept deliberately plain - no cards, no
// icons, no decoration - this is a technical config form.
import { useEffect, useState } from 'react'
import { colors, inputStyle, buttonPrimary, buttonSecondary, buttonGhost, buttonDisabled, cardStyle, pageContentStyle, pillStyle, FONT_MONO } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import HealthCheckPanel from '../prepare/HealthCheckPanel'
import LibraryBackfillPanel from './LibraryBackfillPanel'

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

// ---- Download Playlist ("tandas") ----
// The active playlist is where every new Discover download is appended
// automatically (server side, see devserver/downloadPlaylists.ts). Actions
// here persist immediately - no Save button - and never move or edit tracks
// already in any playlist.
interface PlaylistInfo {
  id: string
  name: string
  trackCount: number
}
interface PlaylistState {
  directory: string
  playlists: PlaylistInfo[]
  active: PlaylistInfo | null
}

const PLAYLIST_API = '/api/bandcamp-proxy/playlists'

function DownloadPlaylistSection() {
  const [state, setState] = useState<PlaylistState | null>(null)
  const [loadError, setLoadError] = useState(false)
  const [mode, setMode] = useState<'idle' | 'choose' | 'create'>('idle')
  const [newName, setNewName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    fetch(PLAYLIST_API)
      .then((r) => r.json())
      .then((s: PlaylistState) => setState(s))
      .catch(() => setLoadError(true))
  }, [])

  async function request(url: string, body: unknown): Promise<PlaylistState | null> {
    setBusy(true)
    setError(null)
    try {
      const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      const json = await res.json()
      if (!res.ok) {
        setError(json.error === 'already_exists' ? 'Ya existe una playlist con ese nombre.' : json.error === 'invalid_name' ? 'Ese nombre no es válido.' : 'No se pudo completar la acción.')
        return null
      }
      setState(json as PlaylistState)
      return json as PlaylistState
    } catch {
      setError('No se pudo completar la acción.')
      return null
    } finally {
      setBusy(false)
    }
  }

  async function select(id: string | null) {
    const next = await request(`${PLAYLIST_API}/active`, { id })
    if (next) setMode('idle')
  }
  async function create() {
    if (!newName.trim() || busy) return
    const next = await request(PLAYLIST_API, { name: newName })
    if (next) {
      setNewName('')
      setMode('idle')
    }
  }

  const active = state?.active ?? null
  const playlists = state?.playlists ?? []
  const toggle = (next: 'choose' | 'create') => {
    setError(null)
    setMode((m) => (m === next ? 'idle' : next))
  }
  const cantChoose = busy || playlists.length === 0

  return (
    <div style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, overflow: 'hidden', marginTop: 20 }}>
      <div style={{ padding: '16px 18px', borderBottom: `1px solid ${colors.divider}` }}>
        <div style={{ fontSize: 15, fontWeight: 700 }}>Download Playlist</div>
        <div style={{ fontSize: 12, color: colors.textFaint, marginTop: 4 }}>Elegí dónde se agregarán automáticamente las próximas descargas.</div>
      </div>

      <div style={{ padding: '16px 18px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, borderBottom: `1px solid ${colors.divider}` }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: colors.textFaint, marginBottom: 6 }}>Tanda activa</div>
          <div style={{ fontSize: 18, fontWeight: 700, color: active ? colors.text : colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {loadError ? 'No se pudieron leer las playlists' : state === null ? '…' : active ? active.name : 'Sin playlist activa'}
          </div>
          {active && (
            <div style={{ fontFamily: FONT_MONO, fontSize: 11, color: colors.textFaint, marginTop: 4 }}>
              {active.trackCount} {active.trackCount === 1 ? 'track' : 'tracks'}
            </div>
          )}
        </div>
        <div style={{ flex: 'none', textAlign: 'right' }}>
          <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: colors.textFaint, marginBottom: 6 }}>Estado</div>
          {active ? <span style={pillStyle(colors.goodWash, colors.good)}>● Activa</span> : <span style={pillStyle(colors.neutralWash, colors.textDim)}>● Inactiva</span>}
        </div>
      </div>

      <div style={{ padding: '14px 18px', display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <button onClick={() => toggle('choose')} disabled={cantChoose} style={cantChoose ? buttonDisabled : mode === 'choose' ? { ...buttonSecondary, borderColor: colors.accent } : buttonSecondary}>
          Cambiar playlist
        </button>
        <button onClick={() => toggle('create')} disabled={busy} style={mode === 'create' ? { ...buttonSecondary, borderColor: colors.accent } : buttonSecondary}>
          Crear nueva playlist
        </button>
        <button onClick={() => select(null)} disabled={busy || !active} style={busy || !active ? { ...buttonDisabled, border: 'none' } : buttonGhost}>
          Sin playlist activa
        </button>
      </div>

      {mode === 'choose' && (
        <div style={{ borderTop: `1px solid ${colors.divider}`, padding: '8px 10px 10px' }}>
          {playlists.map((p) => {
            const isActive = active?.id === p.id
            return (
              <button
                key={p.id}
                onClick={() => (isActive ? setMode('idle') : select(p.id))}
                disabled={busy}
                style={{
                  width: '100%',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 12,
                  padding: 10,
                  marginTop: 2,
                  borderRadius: 8,
                  border: `1px solid ${isActive ? 'oklch(0.60 0.135 280 / 0.5)' : 'transparent'}`,
                  background: isActive ? colors.accentWash : 'transparent',
                  color: colors.text,
                  fontFamily: 'inherit',
                  textAlign: 'left',
                  cursor: busy ? 'default' : 'pointer',
                }}
              >
                <span style={{ width: 8, height: 8, borderRadius: '50%', flex: 'none', background: isActive ? colors.accent : colors.inputBorder }} />
                <span style={{ flex: 1, minWidth: 0, fontSize: 13, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.name}</span>
                <span style={{ fontFamily: FONT_MONO, fontSize: 11, color: colors.textFaint, flex: 'none' }}>
                  {p.trackCount} {p.trackCount === 1 ? 'track' : 'tracks'}
                </span>
                {isActive && <span style={pillStyle(colors.accentWash, colors.accentHover)}>Activa</span>}
              </button>
            )
          })}
        </div>
      )}

      {mode === 'create' && (
        <div style={{ borderTop: `1px solid ${colors.divider}`, padding: '14px 18px', display: 'flex', gap: 10, alignItems: 'center' }}>
          <input
            autoFocus
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && create()}
            placeholder="Nombre de la playlist (ej. PHA — Octubre 2026)"
            style={inputStyle}
          />
          <button onClick={create} disabled={busy || !newName.trim()} style={busy || !newName.trim() ? buttonDisabled : buttonPrimary}>
            Crear
          </button>
          <button onClick={() => toggle('create')} style={buttonGhost}>
            Cancelar
          </button>
        </div>
      )}

      {error && <div style={{ padding: '0 18px 14px', fontSize: 12, color: colors.danger }}>{error}</div>}

      {state && (
        <div style={{ padding: '12px 18px', borderTop: `1px solid ${colors.divider}`, fontSize: 11.5, color: colors.textFaint, lineHeight: 1.6 }}>
          Playlists .m3u8 de PHA, guardadas en <span style={{ fontFamily: FONT_MONO }}>{state.directory}</span>. Los tracks ya descargados no se mueven al cambiar de playlist.
        </div>
      )}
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
    fetch('/api/bandcamp-proxy/config')
      .then((r) => r.json())
      .then((cfg) => {
        const savedFolder = cfg.rekordboxTargetFolderName || ''
        const savedPlaylist = cfg.rekordboxTargetPlaylistName || ''
        setFolderName(savedFolder)
        if (savedPlaylist) {
          setPlaylistChoice(savedPlaylist)
          setNewPlaylistName(savedPlaylist)
        }
      })
      .catch(() => {})
    fetch('/api/rekordbox-review/playlist-folders')
      .then((r) => r.json())
      .then((body: { ok: boolean; rekordboxOpen: boolean; available: boolean; folders: PlaylistFolder[] }) => {
        setRekordboxOpen(body.rekordboxOpen)
        setFolders(body.available ? body.folders : null)
      })
      .catch(() => setLoadError(true))
    fetch('/api/rekordbox-review/playlists')
      .then((r) => r.json())
      .then((body: { ok: boolean; available: boolean; playlists: RealPlaylist[] }) => {
        setPlaylists(body.available ? body.playlists : null)
      })
      .catch(() => setLoadError(true))
  }, [])

  const playlistsInFolder = (playlists ?? []).filter((p) => (folderName ? p.folderName === folderName : p.folderId === null))

  async function handleSave() {
    const name = playlistChoice === NEW_PLAYLIST_OPTION ? newPlaylistName.trim() : playlistChoice
    setSaving(true)
    setSaved(false)
    await fetch('/api/bandcamp-proxy/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rekordboxTargetPlaylistName: name, rekordboxTargetFolderName: folderName || null }),
    }).catch(() => {})
    setSaving(false)
    setSaved(true)
  }

  return (
    <div style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, overflow: 'hidden', marginTop: 20 }}>
      <div style={{ padding: '14px 18px', borderBottom: `1px solid ${colors.divider}`, fontSize: 15, fontWeight: 700 }}>Rekordbox playlist</div>

      {rekordboxOpen && <div style={{ margin: '12px 18px 0', fontSize: 12, color: colors.textDim }}>Rekordbox está abierto - igual se puede leer la lista de playlists/carpetas.</div>}
      {loadError && <div style={{ margin: '12px 18px 0', fontSize: 12, color: colors.danger }}>No pude leer las playlists/carpetas de Rekordbox.</div>}

      <div style={rowStyle}>
        <div style={labelStyle}>Folder</div>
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
            placeholder="e.g. PHA Nuevos"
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
        {saved && <span style={{ fontSize: 12, color: colors.good }}>Saved.</span>}
      </div>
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

      <div style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, overflow: 'hidden' }}>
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

        <div style={rowStyle}>
          <div style={labelStyle}>Bandcamp Subsonic credentials</div>
          <div style={{ fontSize: 12, lineHeight: 1.5, color: subsonicConfigured ? colors.good : colors.warn }}>
            {subsonicConfigured === null && 'Checking...'}
            {subsonicConfigured === true && '✓ Configured (read server-side from frontend/.env.local)'}
            {subsonicConfigured === false && '✗ Not configured — copy frontend/.env.local.example to frontend/.env.local and fill in the Subsonic username/password from Bandcamp Fan Settings → Subsonic.'}
          </div>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', alignItems: 'center', gap: 12 }}>
          <button onClick={handleSave} style={buttonPrimary}>
            Save
          </button>
          {saved && <span style={{ fontSize: 12, color: colors.good }}>Saved.</span>}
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
