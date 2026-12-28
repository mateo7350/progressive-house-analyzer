// The colours of the memory cues drawn on a waveform, with what each one means (shared/colorSystem). No opinion about
// which ones mix: that stays inside game 6.
import { COLORS } from './colorSystem'
import { T } from '../../texts'
import { colors } from '../../app/theme'

export function cueHex(name: string): string {
  return COLORS.find((c) => c.name === name)?.hex ?? colors.textFaint
}

export default function CueLegend() {
  return (
    <div data-cue-legend style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 14px', alignItems: 'center', margin: '8px 0', fontSize: 11, color: colors.textDim }}>
      <span>{T.mixTrainer.cueLegend.memoryCues}</span>
      {COLORS.map((c) => (
        <span key={c.name} style={{ display: 'inline-flex', alignItems: 'center', gap: 5, whiteSpace: 'nowrap' }}>
          <span style={{ width: 0, height: 0, borderLeft: '4.5px solid transparent', borderRight: '4.5px solid transparent', borderTop: `7px solid ${c.hex}` }} />
          {c.keys ?? (c.name === 'PINK' ? T.mixTrainer.cueLegend.voz : T.mixTrainer.cueLegend.neutro)}
        </span>
      ))}
    </div>
  )
}
