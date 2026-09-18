// MIX TRAINER - unified entry point wrapping the games.
//
// FRONT FREEZE: this file NEVER imports from or duplicates the games'
// internals - it only mounts each <XGame /> exactly as it already is.
// Their own layout/CSS/waveform/marker/scoring/timing code is untouched.
//
// Navigation is a simple 'menu' | 'quadrature-count' | 'pivot-match' |
// 'free-pivot' | 'full-mix-planning' state. Each game is a REAL
// conditional mount - leaving a game (back to menu, or the whole Trainer
// section closing) unmounts it entirely: EXIT SESSION, not hide-and-
// resume. Entering a game (including re-entering the same one) always
// creates a fresh component instance, so its in-progress question/score/
// timer state never survives past that session - only localStorage-backed
// high scores persist, via getHighScore()/reportScore(), same as before.
// This also fixes a real bug: the previous "keep every game mounted
// forever under display:none" approach let a game's CDJWaveform canvas
// get measured while zero-sized/hidden, leaving it stuck at the wrong
// size on return. A small floating "← MENU" button is overlaid on top of
// each game (not inserted into their own layout) so their internal DOM
// structure is never touched.
import { useState } from 'react'
import QuadratureCountGame from './games/game1/QuadratureCountGame'
import PivotMatchGame from './games/game2/PivotMatchGame'
import FreePivotEnergyGame from './games/game3/FreePivotEnergyGame'
import FullMixPlanningGame from './games/game4/FullMixPlanningGame'

type Screen = 'menu' | 'quadrature-count' | 'pivot-match' | 'free-pivot' | 'full-mix-planning'

function BackButton({ onClick }: { onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      style={{
        position: 'fixed',
        top: 14,
        right: 14,
        zIndex: 1000,
        background: '#24262b',
        border: '1px solid #3a3d44',
        color: '#e8e8ea',
        fontSize: 12,
        fontWeight: 700,
        letterSpacing: 0.5,
        padding: '8px 14px',
        borderRadius: 4,
        cursor: 'pointer',
      }}
    >
      ← MENU
    </button>
  )
}

interface GameOption {
  screen: Screen
  title: string
  description: string
}

const GAME_OPTIONS: GameOption[] = [
  { screen: 'quadrature-count', title: 'QUADRATURE COUNT', description: 'Entrená velocidad para contar cuadraturas entre dos puntos.' },
  { screen: 'pivot-match', title: 'PIVOT MATCH', description: 'Entrená dónde lanzar Track B para alinear pivots estructurales.' },
  { screen: 'free-pivot', title: 'FREE PIVOT / ENERGY CONTINUITY', description: 'Elegí tus propios pivots y evaluá timing + continuidad de energía.' },
  { screen: 'full-mix-planning', title: 'FULL MIX PLANNING', description: 'Planificá una mezcla completa: Play → Pivot → Close, secciones y matching A/B.' },
]

function MenuView({ onSelect }: { onSelect: (screen: Screen) => void }) {
  return (
    <div style={{ minHeight: '100vh', background: '#0d0e11', fontFamily: 'Helvetica,Arial,sans-serif', color: '#e8e8ea', padding: '28px 24px 40px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 640, margin: '0 auto' }}>
        <div style={{ fontSize: 22, fontWeight: 700, letterSpacing: 0.5, marginBottom: 4 }}>MIX TRAINER</div>
        <div style={{ fontSize: 12, color: '#8b8f97', marginBottom: 24 }}>Elegí un ejercicio.</div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {GAME_OPTIONS.map((opt) => (
            <button
              key={opt.screen}
              onClick={() => onSelect(opt.screen)}
              style={{
                textAlign: 'left',
                background: '#171c26',
                border: '1px solid #2a3242',
                borderRadius: 6,
                padding: '18px 20px',
                cursor: 'pointer',
                color: '#e8e8ea',
              }}
            >
              <div style={{ fontSize: 15, fontWeight: 700, letterSpacing: 0.5, marginBottom: 6, color: '#ffffff' }}>[ {opt.title} ]</div>
              <div style={{ fontSize: 12, color: '#8b8f97' }}>{opt.description}</div>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

export default function MixTrainerApp() {
  const [screen, setScreen] = useState<Screen>('menu')

  return (
    <>
      {screen === 'menu' && <MenuView onSelect={setScreen} />}

      {screen === 'quadrature-count' && (
        <div>
          <BackButton onClick={() => setScreen('menu')} />
          <QuadratureCountGame active />
        </div>
      )}

      {screen === 'pivot-match' && (
        <div>
          <BackButton onClick={() => setScreen('menu')} />
          <PivotMatchGame active />
        </div>
      )}

      {screen === 'free-pivot' && (
        <div>
          <BackButton onClick={() => setScreen('menu')} />
          <FreePivotEnergyGame active />
        </div>
      )}

      {screen === 'full-mix-planning' && (
        <div>
          <BackButton onClick={() => setScreen('menu')} />
          <FullMixPlanningGame active />
        </div>
      )}
    </>
  )
}
