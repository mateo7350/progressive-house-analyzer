// Faithful port of one `sc-for` deck column from the Claude Design export
// (lines 33-105 of the .dc.html): accent dot + "DECK X" label, track select
// + skin buttons on the right, the black screen box, and a footer status
// line. 700px fixed width, exactly as in the export.
import CDJScreen from '../dj-ui/CDJScreen'
import { SKIN_LABELS, TRACKS, skinModeFromLabel, type DeckState } from '../dj-ui/mockData'
import type { WaveformMode } from '../dj-ui/CDJWaveform'

interface DeckColumnProps {
  id: 'A' | 'B'
  accent: string
  isMaster: boolean
  deck: DeckState
  footerStatus: string
  onTrackChange: (trackIndex: number) => void
  onSkinChange: (skin: WaveformMode) => void
}

export default function DeckColumn({ id, accent, isMaster, deck, footerStatus, onTrackChange, onSkinChange }: DeckColumnProps) {
  return (
    <div style={{ width: 700, flex: 'none' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ width: 9, height: 9, borderRadius: 2, background: accent }} />
          <span style={{ fontSize: 13, fontWeight: 700, letterSpacing: 1 }}>DECK {id}</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <select
            value={deck.trackIndex}
            onChange={(e) => onTrackChange(Number(e.target.value))}
            style={{ background: '#24262b', border: '1px solid #3a3d44', color: '#d9dadd', fontSize: 11, padding: '5px 8px', borderRadius: 3 }}
          >
            {TRACKS.map((t, i) => (
              <option key={i} value={i}>
                {t.name} — {t.bpm.toFixed(1)} — {t.key}
              </option>
            ))}
          </select>
          <div style={{ display: 'flex', gap: 2, background: '#17181b', border: '1px solid #2a2d33', borderRadius: 3, padding: 2 }}>
            {SKIN_LABELS.map((label) => {
              const active = deck.skin === skinModeFromLabel(label)
              return (
                <button
                  key={label}
                  onClick={() => onSkinChange(skinModeFromLabel(label))}
                  style={{
                    fontSize: 10,
                    fontWeight: 700,
                    padding: '5px 8px',
                    borderRadius: 2,
                    border: 'none',
                    cursor: 'pointer',
                    background: active ? '#3b7fd9' : 'transparent',
                    color: active ? '#fff' : '#9a9ea5',
                  }}
                >
                  {label}
                </button>
              )
            })}
          </div>
        </div>
      </div>

      <CDJScreen deck={deck} mode={deck.skin} isMaster={isMaster} />

      <div style={{ marginTop: 6, fontSize: 11, color: '#6d7177', textAlign: 'center' }}>{footerStatus}</div>
    </div>
  )
}
