// SETTINGS: "Importar librería vieja al Mix Trainer" - lets the user pick
// a real Rekordbox playlist and register+export every track in it for use
// by the 4 waveform-based Mix Trainer games (see
// devserver/libraryBackfillPlugin.ts for the actual job). The job runs
// entirely server-side (this component only starts it and polls its
// status) - closing this tab, refreshing, or navigating elsewhere never
// stops it; only the Pausar button does, and only between tracks (never
// mid-track - see that plugin's own header comment for why).
import { useEffect, useRef, useState } from 'react'
import { colors, buttonPrimary, buttonSecondary, buttonDisabled, buttonGhost, cardStyle, FONT_MONO } from '../app/theme'

interface PlaylistOption {
  name: string
  trackCount: number
}

type TrackStatus = 'pending' | 'in_progress' | 'eligible' | 'not_eligible' | 'failed'

interface QueueEntry {
  contentId: string
  folderPath: string
  title: string | null
  artist: string | null
  pathExists: boolean
  sourcePlaylist: string
  status: TrackStatus
  detail?: string
}

type JobStatus = 'idle' | 'running' | 'paused' | 'done'

interface JobState {
  status: JobStatus
  playlistNames: string[]
  queue: QueueEntry[]
  currentIndex: number
  startedAt: string | null
  updatedAt: string
  pauseMessage?: string
  awaitingResumeDecision?: boolean
}

const STATUS_URL = '/api/library-backfill/status'
const PLAYLISTS_URL = '/api/library-backfill/playlists'

const OUTCOME_LABEL: Record<TrackStatus, string> = {
  pending: 'Pendiente',
  in_progress: 'Procesando…',
  eligible: 'Elegible',
  not_eligible: 'No importado / sin ANLZ',
  failed: 'Falló',
}
const OUTCOME_COLOR: Record<TrackStatus, string> = {
  pending: colors.textFaint,
  in_progress: colors.accent,
  eligible: colors.good,
  not_eligible: colors.textDim,
  failed: colors.danger,
}

export default function LibraryBackfillPanel() {
  const [playlists, setPlaylists] = useState<PlaylistOption[] | null>(null)
  const [playlistsError, setPlaylistsError] = useState(false)
  const [selectedPlaylists, setSelectedPlaylists] = useState<Set<string>>(new Set())
  const [job, setJob] = useState<JobState | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  async function refreshStatus(): Promise<JobState | null> {
    try {
      const res = await fetch(STATUS_URL)
      if (!res.ok) return null
      const data = (await res.json()) as JobState
      setJob(data)
      return data
    } catch {
      return null
    }
  }

  useEffect(() => {
    fetch(PLAYLISTS_URL)
      .then((r) => r.json())
      .then((d: { playlists?: PlaylistOption[] }) => setPlaylists(d.playlists ?? []))
      .catch(() => setPlaylistsError(true))
    void refreshStatus()
  }, [])

  useEffect(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
    if (job?.status === 'running') {
      pollRef.current = setInterval(() => {
        void refreshStatus()
      }, 2000)
    }
    return () => {
      if (pollRef.current) clearInterval(pollRef.current)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.status])

  function togglePlaylist(name: string) {
    setSelectedPlaylists((prev) => {
      const next = new Set(prev)
      if (next.has(name)) next.delete(name)
      else next.add(name)
      return next
    })
  }

  async function start() {
    if (selectedPlaylists.size === 0 || busy) return
    setBusy(true)
    setError(null)
    try {
      const res = await fetch('/api/library-backfill/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ playlistNames: Array.from(selectedPlaylists) }),
      })
      const data = await res.json()
      if (!res.ok) {
        setError(data.error === 'job_already_in_progress' ? 'Ya hay una importación en curso.' : 'No se pudo empezar la importación.')
        return
      }
      setJob(data as JobState)
    } catch {
      setError('No se pudo empezar la importación.')
    } finally {
      setBusy(false)
    }
  }

  async function pause() {
    setBusy(true)
    try {
      await fetch('/api/library-backfill/pause', { method: 'POST' })
      await refreshStatus()
    } finally {
      setBusy(false)
    }
  }

  async function resume() {
    setBusy(true)
    try {
      const res = await fetch('/api/library-backfill/resume', { method: 'POST' })
      const data = await res.json()
      if (res.ok) setJob(data as JobState)
    } finally {
      setBusy(false)
    }
  }

  // Cancels the current job (whatever finished so far stays registered/
  // exported for real - this only clears the queue state) so a different
  // playlist can be picked. Only offered once the job is paused (pausing
  // always lands cleanly between tracks, so there's never anything unsafe
  // to cancel out from under).
  async function resetJob() {
    setBusy(true)
    setError(null)
    try {
      const res = await fetch('/api/library-backfill/reset', { method: 'POST' })
      if (!res.ok) {
        setError('Pausá la importación antes de cancelarla.')
        return
      }
      setJob(null)
      setSelectedPlaylists(new Set())
    } finally {
      setBusy(false)
    }
  }

  async function resolveInterrupted(action: 'keep' | 'cancel_all') {
    setBusy(true)
    try {
      await fetch('/api/library-backfill/resolve-interrupted', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action }),
      })
      await refreshStatus()
    } finally {
      setBusy(false)
    }
  }

  // Blocking: a track was left mid-processing because the server itself
  // was killed/crashed while working on it (a normal Pausa never leaves a
  // track mid-way - see libraryBackfillPlugin.ts). Nothing else in this
  // panel is shown until the user picks one of these two.
  if (job?.awaitingResumeDecision) {
    const interrupted = job.queue.find((q) => q.status === 'in_progress')
    return (
      <div style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, overflow: 'hidden', marginTop: 20 }}>
        <div style={{ padding: '16px 18px', borderBottom: `1px solid ${colors.divider}` }}>
          <div style={{ fontSize: 15, fontWeight: 700 }}>Importar librería vieja al Mix Trainer</div>
        </div>
        <div style={{ padding: '16px 18px' }}>
          <div style={{ fontSize: 13, marginBottom: 12 }}>
            La importación de <strong>{job.playlistNames.join(', ')}</strong> se interrumpió mientras procesaba{' '}
            <strong>{interrupted?.title || interrupted?.contentId || 'un track'}</strong>. ¿Qué hacemos?
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button onClick={() => resolveInterrupted('keep')} disabled={busy} style={busy ? buttonDisabled : buttonPrimary}>
              Dejar lo ya importado, cancelar ese track
            </button>
            <button onClick={() => resolveInterrupted('cancel_all')} disabled={busy} style={busy ? buttonDisabled : buttonGhost}>
              Cancelar todo
            </button>
          </div>
        </div>
      </div>
    )
  }

  const showSetup = !job || job.status === 'idle' || job.status === 'done'
  const total = job?.queue.length ?? 0
  const doneCount = job ? job.queue.filter((q) => q.status !== 'pending' && q.status !== 'in_progress').length : 0
  const percent = total > 0 ? Math.round((doneCount / total) * 100) : 0
  const current = job?.queue[job.currentIndex]
  const counts = job
    ? job.queue.reduce<Record<TrackStatus, number>>(
        (acc, q) => {
          acc[q.status] += 1
          return acc
        },
        { pending: 0, in_progress: 0, eligible: 0, not_eligible: 0, failed: 0 },
      )
    : null

  return (
    <div style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, overflow: 'hidden', marginTop: 20 }}>
      <div style={{ padding: '16px 18px', borderBottom: `1px solid ${colors.divider}` }}>
        <div style={{ fontSize: 15, fontWeight: 700 }}>Importar librería vieja al Mix Trainer</div>
        <div style={{ fontSize: 12, color: colors.textFaint, marginTop: 4 }}>
          Elegí una o más playlists reales de Rekordbox - solo esos tracks se registran, nunca toda la librería. El proceso sigue del
          lado del servidor aunque cierres esta pestaña; solo se detiene si apretás Pausar.
        </div>
      </div>

      {showSetup && (
        <div style={{ padding: '16px 18px' }}>
          {playlistsError && <div style={{ fontSize: 12, color: colors.danger, marginBottom: 10 }}>No se pudieron leer las playlists de Rekordbox (¿está cerrado?).</div>}
          {!playlistsError && playlists === null && <div style={{ fontSize: 12, color: colors.textFaint, marginBottom: 10 }}>Cargando playlists…</div>}
          {playlists && playlists.length === 0 && !playlistsError && (
            <div style={{ fontSize: 12, color: colors.textFaint, marginBottom: 10 }}>No hay playlists reales en tu Rekordbox todavía.</div>
          )}
          {playlists && playlists.length > 0 && (
            <div style={{ border: `1px solid ${colors.divider}`, borderRadius: 8, marginBottom: 12, overflow: 'hidden' }}>
              {playlists.map((p) => {
                const checked = selectedPlaylists.has(p.name)
                return (
                  <label
                    key={p.name}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 10,
                      padding: '10px 12px',
                      borderBottom: `1px solid ${colors.divider}`,
                      background: checked ? colors.accentWash : 'transparent',
                      cursor: 'pointer',
                    }}
                  >
                    <input type="checkbox" checked={checked} onChange={() => togglePlaylist(p.name)} />
                    <span style={{ flex: 1, fontSize: 13, fontWeight: 600, color: colors.text }}>{p.name}</span>
                    <span style={{ fontFamily: FONT_MONO, fontSize: 11, color: colors.textFaint }}>
                      {p.trackCount} {p.trackCount === 1 ? 'track' : 'tracks'}
                    </span>
                  </label>
                )
              })}
            </div>
          )}

          {job?.status === 'done' && (
            <div style={{ fontSize: 12, color: colors.textFaint, marginBottom: 12 }}>
              Última importación ({job.playlistNames.join(', ')}): {counts?.eligible ?? 0} elegibles, {counts?.not_eligible ?? 0} sin
              importar/ANLZ, {counts?.failed ?? 0} con error.
            </div>
          )}

          {error && <div style={{ fontSize: 12, color: colors.danger, marginBottom: 10 }}>{error}</div>}

          <button onClick={start} disabled={selectedPlaylists.size === 0 || busy} style={selectedPlaylists.size === 0 || busy ? buttonDisabled : buttonPrimary}>
            Empezar importación{selectedPlaylists.size > 1 ? ` (${selectedPlaylists.size} playlists)` : ''}
          </button>
        </div>
      )}

      {job && (job.status === 'running' || job.status === 'paused') && (
        <div style={{ padding: '16px 18px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: colors.textFaint, marginBottom: 6 }}>
            <span>
              {job.playlistNames.join(', ')} - {doneCount} / {total}
            </span>
            <span>{job.status === 'paused' ? 'Pausado' : 'Importando…'}</span>
          </div>
          <div style={{ height: 6, background: colors.inputBorder, borderRadius: 3, overflow: 'hidden', marginBottom: 10 }}>
            <div style={{ height: '100%', width: `${percent}%`, background: colors.accent, transition: 'width 0.3s ease' }} />
          </div>

          {job.status === 'running' && current && (
            <div style={{ fontSize: 12, color: colors.text, marginBottom: 12 }}>
              Procesando: <strong>{current.title || current.contentId}</strong>
              {current.artist ? ` — ${current.artist}` : ''}
            </div>
          )}
          {job.pauseMessage && <div style={{ fontSize: 12, color: colors.danger, marginBottom: 12 }}>{job.pauseMessage}</div>}

          <div style={{ display: 'flex', gap: 10, marginBottom: 14 }}>
            {job.status === 'running' && (
              <button onClick={pause} disabled={busy} style={busy ? buttonDisabled : buttonSecondary}>
                Pausar
              </button>
            )}
            {job.status === 'paused' && (
              <button onClick={resume} disabled={busy} style={busy ? buttonDisabled : buttonPrimary}>
                Reanudar
              </button>
            )}
            {job.status === 'paused' && (
              <button onClick={resetJob} disabled={busy} style={busy ? buttonDisabled : buttonGhost}>
                Cancelar / elegir otra playlist
              </button>
            )}
          </div>
          {error && <div style={{ fontSize: 12, color: colors.danger, marginBottom: 10 }}>{error}</div>}

          <div style={{ maxHeight: 220, overflowY: 'auto', border: `1px solid ${colors.divider}`, borderRadius: 8 }}>
            {job.queue.map((q) => (
              <div
                key={q.contentId}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  gap: 10,
                  padding: '8px 10px',
                  borderBottom: `1px solid ${colors.divider}`,
                  fontSize: 11.5,
                }}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: colors.textDim }}>
                  {q.title || q.contentId}
                  {job.playlistNames.length > 1 && <span style={{ color: colors.textFaint }}> · {q.sourcePlaylist}</span>}
                </span>
                <span style={{ fontFamily: FONT_MONO, color: OUTCOME_COLOR[q.status], flex: 'none' }}>{OUTCOME_LABEL[q.status]}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
