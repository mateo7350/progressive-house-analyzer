// The wheel of the six arcs and the rule of game 6. Only on its setup screen.
import { ARCS } from '../../shared/colorSystem'
import { T } from '../../../texts'
import { colors } from '../../../app/theme'

export function WheelGlossary() {
  return (
    <div data-glossary style={{ marginBottom: 20 }}>
      <div style={{ fontSize: 11, color: colors.textDim, letterSpacing: 1, marginBottom: 10 }}>{T.mixTrainer.game6WheelGlossary.laRuedaDeLosSeis}</div>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6, marginBottom: 10, fontSize: 11.5 }}>
        {[...ARCS, ARCS[0]!].map((c, i) => (
          <span key={i} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            {i > 0 && <span style={{ color: colors.textFaint }}>→</span>}
            <span style={{ width: 14, height: 14, borderRadius: '50%', background: c.hex }} />
            <span><strong>{c.title}</strong> <span style={{ color: colors.textDim }}>{c.keys} · {c.camelot}</span></span>
          </span>
        ))}
      </div>
      <div style={{ fontSize: 11.5, lineHeight: 1.6, color: colors.textDim }}>
        {T.mixTrainer.game6WheelGlossary.sonCompatiblesElMismoArco}
      </div>
    </div>
  )
}
