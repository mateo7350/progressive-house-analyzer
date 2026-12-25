// The side panel of the "⋯" menu: the track's cues (remove one) or "Qué decidió PHA" (what it settled on its own, with the cues
// you removed and the way to put each one back). A removed cue always stays removed until you put it back.
import { useIsPresent } from 'motion/react'
import * as m from 'motion/react-m'
import { colors } from '../app/theme'
import { swatch } from './Timeline'
import type { ReviewState } from './reviewState'
import { formatMs, type ReviewEntry, type ReviewPreview } from './reviewLogic'
import { faint } from './ui'
import { Button } from '../app/ui/Button'
import { T } from '../texts'

export type PanelKind = 'cues' | 'decidido'

const th = { textAlign: 'left', fontWeight: 600, padding: '4px 6px', color: colors.textFaint } as const
const td = { padding: '5px 6px', verticalAlign: 'middle' } as const
const dot = (color: string) => <span aria-hidden="true" style={{ display: 'inline-block', width: 9, height: 9, borderRadius: 3, background: color, marginRight: 6, verticalAlign: -1 }} />

export default function CuesPanel({ kind, entry, preview, review, onClose }: {
  kind: PanelKind
  entry: ReviewEntry
  preview: ReviewPreview | null
  review: ReviewState
  onClose: () => void
}) {
  const t = T.prepare.preparar
  const here = useIsPresent()
  const title = kind === 'cues' ? t.cuesDelTrack : t.menuQueDecidio
  const info = entry.status === 'desactualizado' ? [] : entry.flags.filter((f) => f.severity === 'info')
  const removed = preview?.deletedCues ?? []
  return (
    <m.div role="complementary" aria-label={title} onClick={onClose} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
      style={{ position: 'fixed', inset: 0, background: colors.scrim, zIndex: 900, display: 'flex', justifyContent: 'flex-end', pointerEvents: here ? undefined : 'none' }}>
      <m.div data-side-panel={here ? kind : undefined} onClick={(e) => e.stopPropagation()} initial={{ x: '100%' }} animate={{ x: 0 }} exit={{ x: '100%' }}
        style={{ width: 'min(440px, 94vw)', height: '100%', background: colors.card, borderLeft: `1px solid ${colors.cardBorder}`, overflowY: 'auto', padding: 18, display: 'flex', flexDirection: 'column', gap: 12, boxSizing: 'border-box' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
          <div style={{ fontSize: 16, fontWeight: 800 }}>{title}</div>
          <Button data-panel-close onClick={onClose}>{t.cerrar}</Button>
        </div>

        {kind === 'cues' && (
          <table data-cue-table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
            <thead><tr><th style={th}>#</th><th style={th}>{t.color}</th><th style={th}>{t.posicion}</th><th /></tr></thead>
            <tbody>
              {(preview?.after ?? []).map((c, i) => (
                <tr key={c.analyzer_ms} data-cue-row={Math.round(c.analyzer_ms)} style={{ borderTop: `1px solid ${colors.divider}` }}>
                  <td style={td}>{i + 1}</td>
                  <td style={td}>{dot(swatch(c.color_label))}{c.cue}</td>
                  <td style={{ ...td }}>{formatMs(c.analyzer_ms)}</td>
                  <td style={{ ...td, textAlign: 'right', whiteSpace: 'nowrap' }}>
                    {c.first
                      ? <span style={faint}>{t.primerCue}</span>
                      : <Button data-cue-delete disabled={review.cueBusy} style={{ minHeight: 28, padding: '0 10px' }} onClick={() => void review.deleteCue(entry.key, c.analyzer_ms / 1000)}>{t.quitar}</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {kind === 'decidido' && (
          <div data-pha-decided style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: 13, lineHeight: 1.55, color: colors.textDim }}>
            <div style={faint}>{t.cosasQuePhaResolvio}</div>
            {(preview?.phaDecided ?? []).map((n, i) => <div key={i} data-pha-note={n.kind}>{n.text}</div>)}
            {info.map((f) => <div key={f.code} data-pha-note={f.code}>{f.reason_es}</div>)}
            {!(preview?.phaDecided?.length) && info.length === 0 && removed.length === 0 && <div>{t.nadaQueDecidir}</div>}
          </div>
        )}

        {removed.length > 0 && (
          <div data-deleted-cues style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <div style={{ fontSize: 13, fontWeight: 700 }}>{t.quitadosPorVos}</div>
            {removed.map((d) => (
              <div key={d.decisionId} data-deleted-cue={d.ms} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: colors.textDim, padding: '4px 0', borderTop: `1px solid ${colors.divider}` }}>
                {dot(swatch(d.colorLabel))}
                <span style={{ flex: 1, textDecoration: 'line-through' }}>{formatMs(d.ms)}</span>
                <Button data-cue-undelete disabled={review.cueBusy || !entry.contentId} style={{ minHeight: 28, padding: '0 10px' }}
                  onClick={() => void review.undeleteCue(entry.key, entry.contentId ?? '', d.decisionId)}>{t.volverAPonerElCue}</Button>
              </div>
            ))}
          </div>
        )}
        {review.cueBusy && <div style={faint}>{t.guardandoCue}</div>}
      </m.div>
    </m.div>
  )
}
