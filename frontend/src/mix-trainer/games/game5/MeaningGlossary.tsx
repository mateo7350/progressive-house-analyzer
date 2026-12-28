// What each colour means. Only on the setup screen of game 5: on screen while playing it would be the answer sheet.
import { COLORS, meaningLabel } from '../../shared/colorSystem'
import { T } from '../../../texts'
import { colors } from '../../../app/theme'

export function MeaningGlossary() {
  return (
    <div data-glossary style={{ marginBottom: 20 }}>
      <div className="pha-game-label">{T.mixTrainer.game5MeaningGlossary.queSignificaCadaColor}</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', columnGap: 24 }}>
        {COLORS.map((c) => (
          <div key={c.name} title={c.help} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '7px 0', borderBottom: `1px solid ${colors.divider}`, fontSize: 12 }}>
            <span style={{ flex: 'none', width: 10, height: 10, borderRadius: '50%', background: c.hex, border: `1px solid ${colors.dotEdge}` }} />
            <strong style={{ flex: 'none', minWidth: 62 }}>{c.title}</strong>
            <span style={{ color: colors.textDim }}>{meaningLabel(c)}{c.camelot && ` (${c.camelot})`}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
