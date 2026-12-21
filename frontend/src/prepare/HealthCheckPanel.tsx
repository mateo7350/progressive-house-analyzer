// "Revisar el sistema" (Settings): read-only health check of the PHA <-> Rekordbox setup.
// It only LISTS problems and what to do; it never deletes backups, repairs or installs anything.
import { useState } from 'react'
import { colors, buttonPrimary, buttonDisabled, cardStyle } from '../app/theme'
import { reviewApi, type HealthReport } from './reviewApi'
import { T } from '../texts'

const STATUS_COLOR = { ok: colors.good, warn: colors.warn, fail: colors.danger } as const
const STATUS_ICON = { ok: '✓', warn: '!', fail: '✗' } as const

export default function HealthCheckPanel() {
  const [report, setReport] = useState<HealthReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [showBackups, setShowBackups] = useState(false)

  async function run() {
    setLoading(true)
    setError(null)
    const res = await reviewApi.health()
    if (res.ok) setReport(res.data.health)
    else setError(res.message)
    setLoading(false)
  }

  return (
    <div style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, overflow: 'hidden', marginTop: 20 }}>
      <div style={{ padding: '16px 18px', borderBottom: `1px solid ${colors.cardBorder}` }}>
        <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 4 }}>{T.prepare.healthCheckPanel.revisarElSistema}</div>
        <div style={{ fontSize: 11.5, color: colors.textFaint, lineHeight: 1.5, marginBottom: 10 }}>
          {T.prepare.healthCheckPanel.compruebaQueTodoLoNecesario}
        </div>
        <button onClick={() => void run()} disabled={loading} style={loading ? buttonDisabled : buttonPrimary}>
          {loading ? T.prepare.healthCheckPanel.revisando : T.prepare.healthCheckPanel.revisarAhora}
        </button>
        {error && <div style={{ color: colors.danger, fontSize: 12, marginTop: 8 }}>{error}</div>}
      </div>
      {report && (
        <div style={{ padding: '10px 18px 16px' }}>
          <div style={{ fontSize: 12.5, fontWeight: 700, margin: '4px 0 8px', color: report.ready_to_write ? colors.good : colors.warn }}>{report.summary}</div>
          {report.checks.map((c) => (
            <div key={c.id} style={{ display: 'flex', gap: 10, padding: '7px 0', borderTop: `1px solid ${colors.rowDivider}`, fontSize: 12, lineHeight: 1.5 }}>
              <span style={{ width: 16, flex: 'none', fontWeight: 800, color: STATUS_COLOR[c.status] }}>{STATUS_ICON[c.status]}</span>
              <div>
                <div><b>{c.label}:</b> {c.message}</div>
                {c.fix && <div style={{ color: colors.textDim }}>{T.prepare.healthCheckPanel.queHacer(c.fix)}</div>}
                {c.id === 'backups' && report.backups.count > 0 && (
                  <>
                    <button onClick={() => setShowBackups((v) => !v)} style={{ background: 'none', border: 'none', color: colors.accent, cursor: 'pointer', padding: 0, fontSize: 11.5 }}>
                      {showBackups ? T.prepare.healthCheckPanel.ocultarLaLista : T.prepare.healthCheckPanel.verLaListaDeLa}
                    </button>
                    {showBackups && (
                      <div style={{ marginTop: 4, maxHeight: 180, overflowY: 'auto', fontSize: 11, color: colors.textFaint }}>
                        {report.backups.files.map((f) => <div key={f.name}>{T.prepare.healthCheckPanel.mb(f.modified, f.mb, f.name)}</div>)}
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
