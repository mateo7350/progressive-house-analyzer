// The three zones of Prepare, always on screen: «Para revisar» (questions only the person can answer, by type), «Listos para escribir»
// (tracks whose writing would change Rekordbox) and «Avisos» (what needs something outside PHA). The numbers come from zoneCounts(), the same
// classification the lists use. Red is only for a real system error: «sin grilla» is orange, the rest grey.
import { colors, pillStyle } from '../app/theme'
import { AVISO_CODES, AVISO_META, QUEUE_KINDS, QUEUE_KIND_LABEL, type AvisoCode, type QueueKind, type ZoneCounts } from './reviewLogic'

export type Zone = 'revisar' | 'escribir' | 'avisos'

const card = (active: boolean) => ({
  flex: 1, minWidth: 0, textAlign: 'left' as const, padding: '12px 14px', borderRadius: 10, cursor: 'pointer', fontFamily: 'inherit', color: colors.text,
  border: `1px solid ${active ? colors.accent : colors.cardBorder}`, background: active ? colors.accentWash : colors.card,
})

export default function ZonesBar({ counts, active, ready, onZone, onKind, onAviso }: {
  counts: ZoneCounts
  active: Zone | null
  /** the questions have loaded: until then the question numbers would be wrong, so they show "…" */
  ready: boolean
  onZone: (z: Zone) => void
  onKind: (k: QueueKind) => void
  onAviso: (c: AvisoCode) => void
}) {
  const n = (v: number) => (ready ? v : '…')
  const tone = (t: 'danger' | 'warn' | 'neutral') => (t === 'danger' ? pillStyle(colors.dangerWash, colors.danger) : t === 'warn' ? pillStyle(colors.warnWash, colors.warn) : pillStyle(colors.neutralWash, colors.textDim))
  return (
    <div data-zones style={{ display: 'flex', gap: 10, alignItems: 'stretch', marginBottom: 14 }}>
      <div data-zone="revisar" role="button" tabIndex={0} style={card(active === 'revisar')} onClick={() => onZone('revisar')} onKeyDown={(e) => { if (e.key === 'Enter') onZone('revisar') }}>
        <div style={{ fontSize: 14, fontWeight: 700, marginBottom: 2 }}>Para revisar</div>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
          <span data-zone-count style={{ fontSize: 22, fontWeight: 800, color: colors.warn }}>{n(counts.revisar.questions)}</span>
          <span style={{ fontSize: 12, color: colors.textDim }}>{counts.revisar.questions === 1 ? 'pregunta' : 'preguntas'}</span>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
          {QUEUE_KINDS.filter((k) => !ready || counts.revisar.byKind[k] > 0).map((k) => (
            <button key={k} data-zone-kind={k} style={{ ...pillStyle(colors.warnWash, colors.warn), border: 'none', cursor: 'pointer', fontFamily: 'inherit' }}
              onClick={(e) => { e.stopPropagation(); onKind(k) }}>{QUEUE_KIND_LABEL[k]} {n(counts.revisar.byKind[k])}</button>
          ))}
        </div>
      </div>
      <div data-zone="escribir" role="button" tabIndex={0} style={card(active === 'escribir')} onClick={() => onZone('escribir')} onKeyDown={(e) => { if (e.key === 'Enter') onZone('escribir') }}>
        <div style={{ fontSize: 14, fontWeight: 700, marginBottom: 2 }}>Listos para escribir</div>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
          <span data-zone-count style={{ fontSize: 22, fontWeight: 800, color: colors.good }}>{n(counts.escribir)}</span>
          <span style={{ fontSize: 12, color: colors.textDim }}>{counts.escribir === 1 ? 'tema con cambios para Rekordbox' : 'temas con cambios para Rekordbox'}</span>
        </div>
        <div style={{ fontSize: 11.5, color: colors.textFaint, marginTop: 8 }}>No hace falta aprobar nada. Un tema ya escrito y al día no cuenta.</div>
      </div>
      <div data-zone="avisos" role="button" tabIndex={0} style={card(active === 'avisos')} onClick={() => onZone('avisos')} onKeyDown={(e) => { if (e.key === 'Enter') onZone('avisos') }}>
        <div style={{ fontSize: 14, fontWeight: 700, marginBottom: 2 }}>Avisos</div>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
          <span data-zone-count style={{ fontSize: 22, fontWeight: 800 }}>{counts.avisos.tracks}</span>
          <span style={{ fontSize: 12, color: colors.textDim }}>{counts.avisos.tracks === 1 ? 'tema que necesita algo fuera de PHA' : 'temas que necesitan algo fuera de PHA'}</span>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
          {AVISO_CODES.filter((c) => counts.avisos.byCode[c] > 0).map((c) => (
            <button key={c} data-zone-aviso={c} style={{ ...tone(AVISO_META[c].tone), border: 'none', cursor: 'pointer', fontFamily: 'inherit' }}
              onClick={(e) => { e.stopPropagation(); onAviso(c) }}>{AVISO_META[c].label} {counts.avisos.byCode[c]}</button>
          ))}
        </div>
      </div>
    </div>
  )
}
