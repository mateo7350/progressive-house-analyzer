// MIX TRAINER - unified entry point wrapping the games.
//
// FRONT FREEZE: this file NEVER imports from or duplicates the games'
// internals - it only mounts each <XGame /> exactly as it already is.
// Their own layout/CSS/waveform/marker/scoring/timing code is untouched.
//
// Navigation is a simple 'menu' | 'quadrature-count' | 'pivot-match' |
// 'free-pivot' | 'full-mix-planning' | 'color-meaning' | 'color-compatibility' state. Each game is a REAL
// conditional mount - leaving a game (back to menu, or the whole Trainer
// section closing) unmounts it entirely: EXIT SESSION, not hide-and-
// resume. Entering a game (including re-entering the same one) always
// creates a fresh component instance, so its in-progress question/score/
// timer state never survives past that session - only localStorage-backed
// high scores persist, via getHighScore()/reportScore(), same as before.
// This also fixes a real bug: the previous "keep every game mounted
// forever under display:none" approach let a game's CDJWaveform canvas
// get measured while zero-sized/hidden, leaving it stuck at the wrong
// size on return. A small floating "Exit Session" button is overlaid on top of
// each game (not inserted into their own layout) so their internal DOM
// structure is never touched.
import { useEffect, useMemo, useState } from 'react'
import QuadratureCountGame from './games/game1/QuadratureCountGame'
import PivotMatchGame from './games/game2/PivotMatchGame'
import FreePivotEnergyGame from './games/game3/FreePivotEnergyGame'
import FullMixPlanningGame from './games/game4/FullMixPlanningGame'
import ColorMeaningGame from './games/game5/ColorMeaningGame'
import ColorCompatibilityGame from './games/game6/ColorCompatibilityGame'
import { colors, FONT_UI } from '../app/theme'
import './trainerChrome.css'
import { T } from '../texts'

type Screen = 'menu' | 'quadrature-count' | 'pivot-match' | 'free-pivot' | 'full-mix-planning' | 'color-meaning' | 'color-compatibility'

// Design "Shared Trainer gameplay component rules": Exit Session ends the
// round immediately (no confirmation modal), same as the old "← MENU".
function ExitSessionButton({ onClick }: { onClick: () => void }) {
  const [hover, setHover] = useState(false)
  return (
    <button
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        position: 'fixed',
        top: 14,
        right: 18,
        zIndex: 1000,
        height: 34,
        padding: '0 14px',
        background: colors.bg,
        border: `1px solid ${hover ? colors.dangerSolid : colors.inputBorder}`,
        color: colors.text,
        fontFamily: FONT_UI,
        fontSize: 12,
        fontWeight: 700,
        borderRadius: 6,
        cursor: 'pointer',
      }}
    >
      {T.mixTrainer.mixTrainerApp.salirDelEjercicio}
    </button>
  )
}

interface GameOption {
  screen: Exclude<Screen, 'menu'>
  title: string
  description: string
}

const GAME_OPTIONS: GameOption[] = [
  { screen: 'quadrature-count', title: T.mixTrainer.mixTrainerApp.contarCuadraturas, description: T.mixTrainer.mixTrainerApp.entrenaVelocidadParaContarCuadratu },
  { screen: 'pivot-match', title: T.mixTrainer.mixTrainerApp.calzarElPivot, description: T.mixTrainer.mixTrainerApp.entrenaDondeLanzarElTema },
  { screen: 'free-pivot', title: T.mixTrainer.mixTrainerApp.pivotLibreYEnergia, description: T.mixTrainer.mixTrainerApp.elegiTusPropiosPivotsY },
  { screen: 'full-mix-planning', title: T.mixTrainer.mixTrainerApp.planificarUnaMezcla, description: T.mixTrainer.mixTrainerApp.planificaUnaMezclaCompletaPlay },
  { screen: 'color-meaning', title: T.mixTrainer.mixTrainerApp.queSignificaElColor, description: T.mixTrainer.mixTrainerApp.practicaElCodigoDeLos },
  { screen: 'color-compatibility', title: T.mixTrainer.mixTrainerApp.coloresCompatibles, description: T.mixTrainer.mixTrainerApp.practicaQueArcosSeMezclan },
]

// Decorative bars on each lobby card (design 08). Deterministic per card so
// it doesn't reshuffle on every render; carries no data.
function cardBars(seed: number): number[] {
  const out: number[] = []
  let x = seed * 9301 + 49297
  for (let i = 0; i < 18; i++) {
    x = (x * 9301 + 49297) % 233280
    out.push(4 + Math.round((x / 233280) * 20))
  }
  return out
}

function GameCard({ opt, index, onSelect }: { opt: GameOption; index: number; onSelect: (screen: Screen) => void }) {
  const [hover, setHover] = useState(false)
  const bars = useMemo(() => cardBars(index + 3), [index])
  return (
    <button
      onClick={() => onSelect(opt.screen)}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        textAlign: 'left',
        background: colors.card,
        border: `1px solid ${hover ? colors.cardBorderHover : colors.cardBorder}`,
        borderRadius: 12,
        padding: 20,
        display: 'flex',
        flexDirection: 'column',
        gap: 10,
        cursor: 'pointer',
        color: colors.text,
        fontFamily: FONT_UI,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 2, height: 28 }}>
        {bars.map((h, i) => (
          <div key={i} style={{ width: 3, height: h, borderRadius: 1, background: 'oklch(0.60 0.135 280 / 0.6)' }} />
        ))}
      </div>
      <div style={{ fontSize: 15, fontWeight: 700 }}>{opt.title}</div>
      <div style={{ fontSize: 12, color: colors.textDim, lineHeight: 1.5 }}>{opt.description}</div>
    </button>
  )
}

function MenuView({ onSelect }: { onSelect: (screen: Screen) => void }) {
  return (
    <div style={{ minHeight: '100vh', background: colors.bg, fontFamily: FONT_UI, color: colors.text, padding: '28px 32px 48px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 1360, margin: '0 auto' }}>
        <h1 style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-0.01em', margin: '0 0 4px' }}>{T.mixTrainer.mixTrainerApp.entrenamiento}</h1>
        <div style={{ fontSize: 13, color: colors.textFaint, marginBottom: 24 }}>{T.mixTrainer.mixTrainerApp.elegiUnEjercicio}</div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16 }}>
          {GAME_OPTIONS.map((opt, i) => (
            <GameCard key={opt.screen} opt={opt} index={i} onSelect={onSelect} />
          ))}
        </div>
      </div>
    </div>
  )
}

// `onSessionChange(true)` fires while a game is on screen so the app shell
// can drop its sidebar (design 09: active session is full-bleed, one exit).
export default function MixTrainerApp({ onSessionChange }: { onSessionChange?: (inSession: boolean) => void } = {}) {
  const [screen, setScreen] = useState<Screen>('menu')

  useEffect(() => {
    onSessionChange?.(screen !== 'menu')
    return () => onSessionChange?.(false)
  }, [screen, onSessionChange])

  return (
    <div className="pha-trainer">
      {screen === 'menu' && <MenuView onSelect={setScreen} />}

      {screen === 'quadrature-count' && (
        <div>
          <ExitSessionButton onClick={() => setScreen('menu')} />
          <QuadratureCountGame active />
        </div>
      )}

      {screen === 'pivot-match' && (
        <div>
          <ExitSessionButton onClick={() => setScreen('menu')} />
          <PivotMatchGame active />
        </div>
      )}

      {screen === 'free-pivot' && (
        <div>
          <ExitSessionButton onClick={() => setScreen('menu')} />
          <FreePivotEnergyGame active />
        </div>
      )}

      {screen === 'full-mix-planning' && (
        <div>
          <ExitSessionButton onClick={() => setScreen('menu')} />
          <FullMixPlanningGame active />
        </div>
      )}

      {screen === 'color-meaning' && (
        <div>
          <ExitSessionButton onClick={() => setScreen('menu')} />
          <ColorMeaningGame active />
        </div>
      )}

      {screen === 'color-compatibility' && (
        <div>
          <ExitSessionButton onClick={() => setScreen('menu')} />
          <ColorCompatibilityGame active />
        </div>
      )}
    </div>
  )
}
