// MIX TRAINER - the menu of games, and the one game on screen.
//
// Navigation is one piece of state. Each game is a REAL conditional mount: leaving a game («‹ Entrenamiento», or the
// whole section closing) unmounts it, so its question, score and clock never survive past that session - only the
// records and preferences in localStorage do. (Keeping the games mounted but hidden left the CDJ canvases measured at
// zero size.)
import { useEffect, useState, type ComponentType, type CSSProperties, type ReactNode } from 'react'
import QuadratureCountGame from './games/game1/QuadratureCountGame'
import PivotMatchGame from './games/game2/PivotMatchGame'
import FreePivotEnergyGame from './games/game3/FreePivotEnergyGame'
import FullMixPlanningGame from './games/game4/FullMixPlanningGame'
import ColorMeaningGame from './games/game5/ColorMeaningGame'
import ColorCompatibilityGame from './games/game6/ColorCompatibilityGame'
import WhatSoundsGame from './games/game7/WhatSoundsGame'
import WhatChangedGame from './games/game8/WhatChangedGame'
import FitFragmentsGame from './games/game9/FitFragmentsGame'
import { getHighScore as quadratureRecord } from './games/game1/highScoreStorage'
import { getHighScore as pivotRecord } from './games/game2/pivotMatchHighScoreStorage'
import { getHighScore as meaningRecord } from './games/game5/highScoreStorage'
import { getHighScore as compatibilityRecord } from './games/game6/highScoreStorage'
import { CHANGE_KINDS, SOUND_LEVELS, bestRecord, changeRecord, soundRecord, type ChangeKind, type SoundLevel } from './shared/production/storage'
import { DIFFICULTIES } from './shared/types'
import { ARCS, COLORS } from './shared/colorSystem'
import { TrainerExit } from './shared/frameHooks'
import { colors, FONT_UI } from '../app/theme'
import './trainerChrome.css'
import { T } from '../texts'

type Screen = 'menu' | 'quadrature-count' | 'pivot-match' | 'free-pivot' | 'full-mix-planning' | 'color-meaning' | 'color-compatibility' | 'what-sounds' | 'what-changed' | 'fit-fragments'

const t = T.mixTrainer.mixTrainerApp

const GAMES: Record<Exclude<Screen, 'menu'>, ComponentType<{ active?: boolean }>> = {
  'quadrature-count': QuadratureCountGame,
  'pivot-match': PivotMatchGame,
  'free-pivot': FreePivotEnergyGame,
  'full-mix-planning': FullMixPlanningGame,
  'color-meaning': ColorMeaningGame,
  'color-compatibility': ColorCompatibilityGame,
  'what-sounds': WhatSoundsGame,
  'what-changed': WhatChangedGame,
  'fit-fragments': FitFragmentsGame,
}

const delay = (ms: number): CSSProperties => ({ animationDelay: `${ms}ms` })
const slide = (px: number): CSSProperties => ({ '--to': `${px}px` }) as CSSProperties

/** The drawing of each card: what the game is about. It only moves under the mouse or the focus. */
function Art({ children }: { children: ReactNode }) {
  return <svg className="pha-game-art" viewBox="0 0 190 48" aria-hidden>{children}</svg>
}

const quadratureArt = (
  <Art>
    <rect className="mark" x="0" y="4" width="3" height="40" />
    {[0, 1, 2, 3].map((i) => <rect key={i} className="step" x={7 + i * 43} y="16" width="38" height="16" rx="2" style={delay(i * 300)} />)}
    <rect className="mark" x="180" y="4" width="3" height="40" />
  </Art>
)

/** The lower track slides until its pivot falls under the upper one's. */
const pivotArt = (top: number, bottom: number, width: number) => (
  <Art>
    <rect x="0" y="8" width="160" height="14" rx="2" />
    <rect className="mark" x={top} y="3" width="3" height="24" />
    <g className="slide" style={slide(top - bottom)}>
      <rect className="soft" x="0" y="28" width={width} height="14" rx="2" />
      <rect className="mark" x={bottom} y="24" width="3" height="22" />
    </g>
  </Art>
)

const planArt = (
  <Art>
    <rect x="0" y="8" width="50" height="14" rx="2" />
    <rect className="soft" x="55" y="8" width="62" height="14" rx="2" />
    <rect className="soft enter" x="40" y="30" width="62" height="14" rx="2" />
    <rect className="enter" x="107" y="30" width="50" height="14" rx="2" style={delay(400)} />
  </Art>
)

/** Two rows of two blocks: the lower one slides until the cuts fall together. */
const fitArt = (
  <Art>
    <rect x="0" y="8" width="96" height="14" rx="2" />
    <rect className="soft" x="100" y="8" width="60" height="14" rx="2" />
    <g className="slide" style={slide(48)}>
      <rect className="soft" x="0" y="28" width="48" height="14" rx="2" />
      <rect x="52" y="28" width="80" height="14" rx="2" />
    </g>
  </Art>
)

const meaningArt = (
  <Art>
    <circle className="pick" cx="18" cy="24" r="16" style={{ fill: COLORS.find((c) => c.name === 'PURPLE')!.hex }} />
  </Art>
)

const compatibilityArt = (
  <Art>
    {[ARCS[0]!, ARCS[1]!, ARCS[2]!, ARCS[4]!].map((c, i) => <circle key={c.name} className="pick" cx={18 + i * 42} cy="24" r="16" style={{ fill: c.hex, ...delay(i * 250) }} />)}
  </Art>
)

/** Three bars: the one in the middle goes off. */
const soundsArt = (
  <Art>
    <rect x="0" y="4" width="134" height="10" rx="2" />
    <rect className="mark off" x="0" y="19" width="134" height="10" rx="2" />
    <rect x="0" y="34" width="134" height="10" rx="2" />
  </Art>
)

/** Two almost equal columns: the middle one of the right one goes off. */
const changedArt = (
  <Art>
    {[0, 74].map((x) => [4, 19, 34].map((y) => <rect key={`${x}-${y}`} className={y !== 19 ? undefined : x ? 'mark off' : 'mark'} x={x} y={y} width="60" height="10" rx="2" />))}
  </Art>
)

interface Card { screen: Exclude<Screen, 'menu'>; title: string; description: string; art: ReactNode; record: () => string | null }

const DIFFICULTY_NAMES = { easy: T.mixTrainer.game1QuadratureCountGame.facil, medium: T.mixTrainer.game1QuadratureCountGame.media, hard: T.mixTrainer.game1QuadratureCountGame.dificil, extreme: T.mixTrainer.game1QuadratureCountGame.extrema }

const some = (value: number, words: (v: number) => string): string | null => (value > 0 ? words(value) : null)

const soundLevelName = (level: SoundLevel): string => T.mixTrainer.game7WhatSounds.range(...(level.split('-').map(Number) as [number, number]))
const CHANGE_NAMES: Record<ChangeKind, string> = { parts: T.mixTrainer.game8WhatChanged.theParts, knobs4: T.mixTrainer.game8WhatChanged.basicFour, knobs8: T.mixTrainer.game8WhatChanged.allEight }
/** One record per option: the highest one, saying of which. */
function optionRecord<V>(options: readonly V[], record: (option: V) => number, name: (option: V) => string): string | null {
  const best = bestRecord(options, record)
  return best ? t.recordEn(best.value, name(best.option)) : null
}

const GROUPS: { title: string; cards: Card[] }[] = [
  {
    title: t.conTusTracks,
    cards: [
      {
        screen: 'quadrature-count', title: t.contarCuadraturas, description: t.cuantasHayEntreDosPuntos, art: quadratureArt,
        record: () => {
          // one record per difficulty: the highest one, saying of which
          const best = DIFFICULTIES.map((d) => ({ d, value: quadratureRecord(d) })).sort((a, b) => b.value - a.value)[0]!
          return best.value > 0 ? t.recordEn(best.value, DIFFICULTY_NAMES[best.d]) : null
        },
      },
      { screen: 'pivot-match', title: t.calzarElPivot, description: t.dondeLanzasElTrackB, art: pivotArt(104, 60, 112), record: () => some(pivotRecord(), t.record) },
      { screen: 'free-pivot', title: t.pivotLibre, description: t.elegisVosLosDosPivots, art: pivotArt(44, 122, 160), record: () => null },
      { screen: 'full-mix-planning', title: t.planificarUnaMezcla, description: t.dePuntaAPunta, art: planArt, record: () => null },
      { screen: 'fit-fragments', title: T.mixTrainer.fitFragments.titulo, description: T.mixTrainer.fitFragments.descripcion, art: fitArt, record: () => null },
    ],
  },
  {
    title: t.losColores,
    cards: [
      { screen: 'color-meaning', title: t.queSignificaElColor, description: t.elCodigoDeLosCues, art: meaningArt, record: () => some(meaningRecord(), t.mejorRacha) },
      { screen: 'color-compatibility', title: t.coloresCompatibles, description: t.queColorVaConCual, art: compatibilityArt, record: () => some(compatibilityRecord(), t.mejorRacha) },
    ],
  },
  {
    title: t.produccion,
    cards: [
      { screen: 'what-sounds', title: t.queSuena, description: t.escuchaUnLoop, art: soundsArt, record: () => optionRecord(SOUND_LEVELS, soundRecord, soundLevelName) },
      { screen: 'what-changed', title: t.queCambio, description: t.encontraLaDiferencia, art: changedArt, record: () => optionRecord(CHANGE_KINDS, changeRecord, (kind) => CHANGE_NAMES[kind]) },
    ],
  },
]

function MenuView({ onSelect }: { onSelect: (screen: Screen) => void }) {
  return (
    <div style={{ minHeight: '100vh', background: colors.bg, fontFamily: FONT_UI, color: colors.text, padding: '28px 32px 48px', boxSizing: 'border-box' }}>
      <div style={{ maxWidth: 1360, margin: '0 auto' }}>
        <h1 style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-0.01em', margin: '0 0 20px' }}>{t.entrenamiento}</h1>
        {GROUPS.map((group) => (
          <section key={group.title} aria-label={group.title} style={{ marginBottom: 28 }}>
            <h2 style={{ fontSize: 13, fontWeight: 700, color: colors.textDim, margin: '0 0 12px' }}>{group.title}</h2>
            <div className="pha-game-tiles">
              {group.cards.map((card) => {
                const record = card.record()
                return (
                  <button type="button" key={card.screen} className="pha-game-tile" onClick={() => onSelect(card.screen)}>
                    {card.art}
                    <span style={{ fontSize: 15, fontWeight: 700 }}>{card.title}</span>
                    <span style={{ fontSize: 12.5, color: colors.textDim, lineHeight: 1.5 }}>{card.description}</span>
                    {record && <span data-record className="pha-game-record">{record}</span>}
                  </button>
                )
              })}
            </div>
          </section>
        ))}
      </div>
    </div>
  )
}

// `onSessionChange(true)` fires while a game is on screen so the app shell drops its sidebar.
export default function MixTrainerApp({ onSessionChange }: { onSessionChange?: (inSession: boolean) => void } = {}) {
  const [screen, setScreen] = useState<Screen>('menu')

  useEffect(() => {
    onSessionChange?.(screen !== 'menu')
    return () => onSessionChange?.(false)
  }, [screen, onSessionChange])

  const Game = screen === 'menu' ? null : GAMES[screen]
  return (
    <TrainerExit.Provider value={() => setScreen('menu')}>
      <div key={screen} className="pha-trainer pha-enter">
        {Game ? <Game active /> : <MenuView onSelect={setScreen} />}
      </div>
    </TrainerExit.Provider>
  )
}
