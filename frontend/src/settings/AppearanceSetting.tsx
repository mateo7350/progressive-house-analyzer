// Ajustes · «Apariencia»: Oscuro or Claro. The change is immediate (only <html> changes: nothing is re-mounted) and saved
// on this computer. Each card previews its own mode, so it is painted with that mode's palette, not with the current one.
import { useState } from 'react'
import { PALETTES, applyTheme, cardStyle, colors, readTheme, waveMarker, type ThemeMode } from '../app/theme'
import { T } from '../texts'

const MODES: ThemeMode[] = ['dark', 'light']
const WAVE = 'M0 10h8l4-7 4 13 4-9h9l4-7 4 14 4-10h9l4-7 4 13 4-9h9l4-7 4 14 4-10h37'

function Preview({ mode }: { mode: ThemeMode }) {
  const p = PALETTES[mode]
  return (
    <svg viewBox="0 0 160 90" width="100%" aria-hidden="true" style={{ display: 'block' }}>
      <rect width="160" height="90" rx="5" fill={p.bg} />
      {[21, 18, 19].map((width, i) => <rect key={i} x="9" y={11 + i * 11} width={width} height="4" rx="1.5" fill={p.textFaint} />)}
      <rect x="42" y="10" width="108" height="70" rx="5" fill={p.card} stroke={p.cardBorder} />
      <rect x="51" y="18" width="56" height="6" rx="2" fill={p.text} />
      {/* the waveform keeps its black background in both modes */}
      <rect x="51" y="30" width="90" height="21" rx="2" fill={waveMarker.black} />
      <path d={WAVE} transform="translate(54 31) scale(0.66 1)" fill="none" stroke={waveMarker.wave} strokeWidth="1.6" />
      <rect x="51" y="59" width="37" height="12" rx="3" fill={p.lime} />
    </svg>
  )
}

export default function AppearanceSetting() {
  const [mode, setMode] = useState<ThemeMode>(readTheme)
  const t = T.settings.appearance
  const choose = (next: ThemeMode): void => {
    applyTheme(next)
    setMode(next)
  }
  return (
    <div data-appearance style={{ ...cardStyle, maxWidth: 620, borderRadius: 12, padding: '16px 18px', marginBottom: 20 }}>
      <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 12 }}>{t.apariencia}</div>
      <div role="radiogroup" aria-label={t.apariencia} style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
        {MODES.map((m) => {
          const on = mode === m
          return (
            <label key={m} data-theme-option={m} style={{ display: 'flex', flexDirection: 'column', gap: 10, width: 180, padding: 10, borderRadius: 10, cursor: 'pointer', border: `2px solid ${on ? colors.limeEdge : colors.buttonBorder}` }}>
              <Preview mode={m} />
              <span style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600 }}>
                <input type="radio" name="theme" value={m} checked={on} onChange={() => choose(m)} style={{ margin: 0, accentColor: colors.limeEdge }} />
                {t[m]}
              </span>
            </label>
          )
        })}
      </div>
    </div>
  )
}
