// The wheel of the six arcs and the rule of game 6. Only on its setup screen: pointing at a colour lights the ones
// that go with it.
import { useState } from 'react'
import { ARCS } from '../../shared/colorSystem'
import { ARC_HALF, ARC_STEP, arcSector } from '../../shared/arcSector'
import { ARC_WHEEL } from './arcWheel.generated'
import { T } from '../../../texts'
import { colors } from '../../../app/theme'

const SIZE = 132
const OUTER = 62
const INNER = 36

export function WheelGlossary() {
  const t = T.mixTrainer.game6WheelGlossary
  const [shown, setShown] = useState(ARCS[0]!.name)
  const base = ARCS.find((c) => c.name === shown)!
  const goes = ARC_WHEEL.compatible[shown]!
  const names = [base, ...ARCS.filter((c) => c.name !== shown && goes.includes(c.name))].map((c) => c.title)
  return (
    <div data-glossary style={{ display: 'flex', alignItems: 'center', gap: 24, flexWrap: 'wrap', marginBottom: 20 }}>
      <svg width={SIZE} height={SIZE} viewBox={`0 0 ${SIZE} ${SIZE}`} role="group" aria-label={t.laRueda}>
        {ARCS.map((c, i) => (
          <path key={c.name} d={arcSector(SIZE / 2, OUTER, INNER, i * ARC_STEP - ARC_HALF, i * ARC_STEP + ARC_HALF)} fill={c.hex} data-arc={c.name} data-lit={goes.includes(c.name)} tabIndex={0} role="img" aria-label={c.title}
            onMouseEnter={() => setShown(c.name)} onFocus={() => setShown(c.name)}
            style={{ opacity: goes.includes(c.name) ? 1 : 0.2, stroke: colors.dotEdge, transition: 'opacity var(--pha-tap) var(--pha-ease)' }} />
        ))}
      </svg>
      <div style={{ flex: '1 1 220px' }} aria-live="polite">
        <div className="pha-game-label">{t.laRueda}</div>
        <div style={{ fontSize: 14, fontWeight: 700, marginBottom: 4 }}>{t.vaCon(base.title, `${names.slice(0, -1).join(', ')}${t.y}${names.at(-1)}`)}</div>
        <div style={{ fontSize: 12, color: colors.textDim, marginBottom: 8 }}>{base.keys} ({base.camelot})</div>
        <div className="pha-game-hint">{t.pasaElMouse}</div>
      </div>
    </div>
  )
}
