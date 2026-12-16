// The wheel of the six arcs and the rule of game 6. Only on its setup screen.
import { ARCS } from '../../shared/colorSystem'

export function WheelGlossary() {
  return (
    <div data-glossary style={{ marginBottom: 20 }}>
      <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 10 }}>LA RUEDA DE LOS SEIS ARCOS</div>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6, marginBottom: 10, fontSize: 11.5 }}>
        {[...ARCS, ARCS[0]!].map((c, i) => (
          <span key={i} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            {i > 0 && <span style={{ color: 'oklch(0.52 0.012 250)' }}>→</span>}
            <span style={{ width: 14, height: 14, borderRadius: '50%', background: c.hex }} />
            <span><strong>{c.title}</strong> <span style={{ color: 'oklch(0.68 0.01 250)' }}>{c.keys} · {c.camelot}</span></span>
          </span>
        ))}
      </div>
      <div style={{ fontSize: 11.5, lineHeight: 1.6, color: 'oklch(0.68 0.01 250)' }}>
        Son compatibles el mismo arco y sus dos vecinos: los vecinos, por su borde. La relativa mayor o menor ya está dentro de cada arco.
        A dos o tres pasos no son compatibles.
      </div>
    </div>
  )
}
