// "Revisar el sistema" (Settings): read-only health check of the PHA <-> Rekordbox setup.
// It only LISTS problems and what to do; it never deletes backups, repairs or installs anything.
// Every mark comes from its real check; while the answer is on the way the lines have none. When it ends: one line and
// «Ver detalle», and whatever is not right stays open under it.
import { useState } from 'react'
import { Check, CircleAlert, TriangleAlert } from 'lucide-react'
import { colors } from '../app/theme'
import { reviewApi, type HealthReport } from './reviewApi'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { ErrorBox } from '../app/ui/ErrorBox'
import SettingsCard from '../settings/SettingsCard'

const t = T.prepare.healthCheckPanel
const MARK = { ok: { Icon: Check, word: t.bien }, warn: { Icon: TriangleAlert, word: t.atencion }, fail: { Icon: CircleAlert, word: t.mal } } as const
const line = { display: 'flex', gap: 10, padding: '8px 0', borderTop: `1px solid ${colors.divider}`, fontSize: 12.5, lineHeight: 1.5 } as const

export default function HealthCheckPanel() {
  const [report, setReport] = useState<HealthReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [detail, setDetail] = useState(false)
  const [showBackups, setShowBackups] = useState(false)

  async function run() {
    setLoading(true)
    setError(null)
    const res = await reviewApi.health()
    if (res.ok) {
      setReport(res.data.health)
      setDetail(false)
    } else setError(res.message)
    setLoading(false)
  }

  const shown = report && !loading ? report.checks.filter((c) => detail || c.status !== 'ok') : []

  return (
    <SettingsCard data-settings="health" title={t.revisarElSistema} hint={t.miraQueTodo} action={<Button onClick={() => void run()} disabled={loading}>{loading ? t.revisando : t.revisar}</Button>}>
      {error && <ErrorBox what={t.noSePudoRevisar} still={t.noSeCambioNada} detail={error} onRetry={() => void run()} style={{ marginTop: 12 }} />}
      {loading && (
        <div style={{ marginTop: 12 }} aria-hidden>
          {Object.values(t.queSeRevisa).map((name) => <div key={name} style={line}><span style={{ width: 16, flex: 'none' }} /><span>{name}</span></div>)}
        </div>
      )}
      {report && !loading && (
        <div className="pha-enter" style={{ marginTop: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 8 }}>
            <Notice kind={report.ready_to_write ? 'ok' : 'warn'} role="status" style={{ fontSize: 13, fontWeight: 700 }}>{report.summary}</Notice>
            <Button kind="text" aria-expanded={detail} onClick={() => setDetail((v) => !v)} style={{ flex: 'none' }}>{detail ? t.ocultarDetalle : t.verDetalle}</Button>
          </div>
          {shown.map((c) => {
            const { Icon, word } = MARK[c.status]
            return (
              <div key={c.id} data-check={c.id} data-status={c.status} style={line}>
                <span style={{ width: 16, flex: 'none' }}><Icon size={15} role="img" aria-label={word} style={{ marginTop: 2 }} /></span>
                <div style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
                  <div><b>{c.label}:</b> {c.message}</div>
                  {c.fix && <div style={{ color: colors.textDim }}>{t.queHacer(c.fix)}</div>}
                  {c.id === 'backups' && report.backups.count > 0 && (
                    <>
                      <Button small kind="text" aria-expanded={showBackups} onClick={() => setShowBackups((v) => !v)}>{showBackups ? t.ocultarLaLista : t.verLaListaDeLa}</Button>
                      {showBackups && (
                        <div style={{ marginTop: 4, maxHeight: 180, overflowY: 'auto', fontSize: 11.5, color: colors.textFaint }}>
                          {report.backups.files.map((f) => <div key={f.name}>{t.mb(f.modified, f.mb, f.name)}</div>)}
                        </div>
                      )}
                    </>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}
    </SettingsCard>
  )
}
