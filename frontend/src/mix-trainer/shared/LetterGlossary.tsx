// A short "what does each letter mean" panel, shared by games 5 and 6's setup screens - plain language, no model or
// threshold jargon (SegNet, umbral de voz, etc.), since the player training here never needs to know how the app
// detects anything, only what a DJ would actually hear. Deliberately shown ONLY on the setup screen, never while
// playing: Game 5 tests exactly this knowledge, so leaving it visible during play would turn it into a cheat sheet.
import { ALL_LETTERS, LETTER_HELP, LETTER_LABEL } from './colorSystem'

export function LetterGlossary() {
  return (
    <div style={{ marginBottom: 20 }}>
      <div style={{ fontSize: 11, color: 'oklch(0.68 0.01 250)', letterSpacing: 1, marginBottom: 10 }}>QUÉ SIGNIFICA CADA LETRA</div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {ALL_LETTERS.map((letter) => (
          <div key={letter} style={{ display: 'flex', gap: 10, padding: '8px 10px', borderRadius: 6, background: 'oklch(0.23 0.014 250)', border: '1px solid oklch(0.30 0.014 250)' }}>
            <div style={{ flex: 'none', width: 22, height: 22, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 11, fontWeight: 700, background: 'oklch(0.60 0.135 280)', color: '#fff' }}>
              {letter}
            </div>
            <div style={{ fontSize: 11.5, lineHeight: 1.5 }}>
              <strong>{LETTER_LABEL[letter]}</strong>
              <span style={{ color: 'oklch(0.68 0.01 250)' }}> — {LETTER_HELP[letter]}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
