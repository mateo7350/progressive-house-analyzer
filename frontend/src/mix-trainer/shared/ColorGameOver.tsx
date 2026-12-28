// The end of a round of the two colour games.
import { Button } from '../../app/ui/Button'
import { T } from '../../texts'

export default function ColorGameOver({ streak, record, onAgain, onOptions }: { streak: number; record: number; onAgain: () => void; onOptions: () => void }) {
  const t = T.mixTrainer.frame
  return (
    <div data-gameover className="pha-game-card" style={{ textAlign: 'center' }}>
      <div className="pha-game-label">{t.tuRacha}</div>
      <div style={{ fontSize: 48, fontWeight: 800, lineHeight: 1.1, marginBottom: 6 }}>{streak}</div>
      {record > 0 && <div className="pha-game-record">{t.tuRecordEs(record)}</div>}
      <div style={{ display: 'flex', gap: 10, justifyContent: 'center', marginTop: 20 }}>
        <Button onClick={onAgain} kind="primary">{t.otraVez}</Button>
        <Button onClick={onOptions}>{t.cambiarOpciones}</Button>
      </div>
    </div>
  )
}
