// The colours of the memory cues drawn on a waveform, with what each one means (shared/colorSystem). No opinion about
// which ones mix: that stays inside game 6.
import { COLORS } from './colorSystem'
import { T } from '../../texts'

export function cueHex(name: string): string {
  return COLORS.find((c) => c.name === name)?.hex ?? '#888888'
}

export default function CueLegend() {
  return (
    <div data-cue-legend style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 14px', alignItems: 'center', margin: '8px 0', fontSize: 11, color: 'oklch(0.68 0.01 250)' }}>
      <span>{T.mixTrainer.cueLegend.memoryCues}</span>
      {COLORS.map((c) => (
        <span key={c.name} style={{ display: 'inline-flex', alignItems: 'center', gap: 5, whiteSpace: 'nowrap' }}>
          <span style={{ width: 9, height: 9, borderRadius: 2, background: c.hex }} />
          {c.keys ?? (c.name === 'PINK' ? T.mixTrainer.cueLegend.voz : T.mixTrainer.cueLegend.neutro)}
        </span>
      ))}
    </div>
  )
}
