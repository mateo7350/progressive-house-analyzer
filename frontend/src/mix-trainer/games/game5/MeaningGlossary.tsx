// What each colour means. Only on the setup screen of game 5: on screen while playing it would be the answer sheet.
import { COLORS } from '../../shared/colorSystem'
import { T } from '../../../texts'

export function MeaningGlossary() {
  return (
    <div data-glossary style={{ marginBottom: 20 }}>
      <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 10 }}>{T.mixTrainer.game5MeaningGlossary.queSignificaCadaColor}</div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {COLORS.map((c) => (
          <div key={c.name} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '6px 10px', borderRadius: 6, background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.30 0.014 250)' }}>
            <div style={{ flex: 'none', width: 18, height: 18, borderRadius: '50%', background: c.hex }} />
            <div style={{ fontSize: 11.5, lineHeight: 1.5 }}>
              <strong>{c.title}</strong>
              <span style={{ color: 'oklch(0.68 0.01 250)' }}> — {c.keys ? T.mixTrainer.game5MeaningGlossary.camelot(c.keys, c.camelot) : c.help}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
