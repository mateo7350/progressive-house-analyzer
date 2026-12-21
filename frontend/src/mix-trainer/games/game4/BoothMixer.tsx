// GAME 4 - "Make the mix" mixer column (design-export-v1, "Game 4 CDJ
// Booth.dc.html"). Purely presentational: every value and handler comes from
// FullMixPlanningGame, which owns the plan and the engine. The two CDJs on
// either side are the frozen dj-ui components, rendered by the caller.
//
// Accent: indigo (the app accent), per the project decision - the booth's
// original amber is NOT used. The loop knob numerals / size strip keep a warm
// hardware glow, like the physical CDJ beat-loop buttons in the reference.
import type { CSSProperties, ReactNode } from 'react'
import { colors, FONT_MONO } from '../../../app/theme'
import { T } from '../../../texts'

export interface BoothSection {
  id: string
  tag: string // "S1"
  q: number
  /** Active loop length in beats (null = no loop). */
  loopBeats: number | null
  /** Which knob started the current loop (UI only, drives the glow). */
  loopSeed: 4 | 8 | null
  selected: boolean
  /** True when this section is looped while it's the "Main" track for its
   * phase (Track A in Pre-Pivot, Track B in Post-Pivot) - never blocks the
   * loop, only flags it as a mistake (see isMainLoopViolation()). */
  invalidLoop: boolean
}

export interface BoothConnection {
  id: string
  label: string
  consistent: boolean
}

interface Props {
  phaseLabel: string
  onCyclePhase: () => void
  trackAName: string
  trackBName: string
  /** e.g. "6Q" or "6 / 8Q" (entered effective / physical window, guide-gated). */
  trackASummary: string
  trackBSummary: string
  sectionsA: BoothSection[]
  sectionsB: BoothSection[]
  onSelect: (side: 'A' | 'B', id: string) => void
  onRemove: (side: 'A' | 'B', id: string) => void
  onQStep: (side: 'A' | 'B', id: string, dir: 1 | -1) => void
  onLoopTap: (side: 'A' | 'B', id: string, seed: 4 | 8) => void
  onAdd: (side: 'A' | 'B') => void
  connections: BoothConnection[]
  onRemoveConnection: (id: string) => void
  structureLabel: string
  structureConsistent: boolean
  /** 0..100 - shorter effective total / longer effective total. */
  structurePct: number
  messages: string[]
  onBack: () => void
  onContinue: () => void
  onMemoryTest: () => void
  memoryTestLabel: string
  continueDisabled: boolean
}

const HW_BORDER = 'oklch(0.28 0.014 250)'
const GLOW = 'oklch(0.72 0.15 80)'
// "2" removed - never actually reachable (tapLoop's doubling sequence
// starts at 4 or 8 and only ever doubles: 4/8, 16, 32, 64), it was dead
// filler in the strip. Centering below is now 3 fixed slots (prev/current/
// next) instead of a sliding+overflow-clipped strip, so the last value (64)
// always renders in the same visible slot as any other - no edge clipping.
const SIZE_VALUES = [1, 4, 8, 16, 32, 64]
// Both the Q-step row and the loop-size strip share this exact width/
// centering so their midpoints line up pixel-for-pixel.
const CENTER_COL_WIDTH = 114

function loopLabel(beats: number): string {
  if (beats === 32) return T.mixTrainer.game4BoothMixer.b321q
  if (beats === 64) return T.mixTrainer.game4BoothMixer.b642q
  return `${beats}b`
}

const iconBtn: CSSProperties = { cursor: 'pointer', color: colors.textFaint, fontSize: 13, background: 'none', border: 'none', padding: 0, fontFamily: 'inherit' }

function LoopKnob({ seed, active, onTap }: { seed: 4 | 8; active: boolean; onTap: () => void }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
      <button
        onClick={onTap}
        style={{
          width: 30,
          height: 30,
          borderRadius: '50%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          cursor: 'pointer',
          padding: 0,
          background: 'radial-gradient(circle at 35% 30%, oklch(0.30 0.010 250), oklch(0.05 0.006 250) 75%)',
          border: `1px solid ${active ? GLOW : 'oklch(0.24 0.014 250)'}`,
          boxShadow: active ? `inset 0 1px 3px oklch(0 0 0 / 0.7), 0 0 8px oklch(0.75 0.18 80 / 0.45)` : 'inset 0 1px 3px oklch(0 0 0 / 0.7)',
        }}
      >
        <span style={{ fontFamily: FONT_MONO, fontSize: 13, fontWeight: 700, color: GLOW, textShadow: active ? '0 0 6px oklch(0.75 0.18 80 / 0.9)' : 'none' }}>{seed}</span>
      </button>
      <div style={{ width: 1, height: 10, background: HW_BORDER }} />
      <div style={{ border: `1px solid ${HW_BORDER}`, borderRadius: 3, padding: '1px 6px', fontSize: 7, fontWeight: 600, color: 'oklch(0.55 0.012 250)' }}>{seed === 4 ? '1/2X' : '2X'}</div>
    </div>
  )
}

function SectionCard({
  side,
  section,
  props,
}: {
  side: 'A' | 'B'
  section: BoothSection
  props: Props
}) {
  // Resting state (no loop yet) previews "4" centered, unlit - same as
  // before, just via the new fixed-slot renderer below.
  const idx = section.loopBeats != null ? SIZE_VALUES.indexOf(section.loopBeats) : SIZE_VALUES.indexOf(4)
  const lit = (seed: 4 | 8) => section.loopBeats != null && section.loopSeed === seed
  // Fixed 3-slot window (prev/current/next) instead of a sliding strip
  // clipped by overflow:hidden - the current value always renders in the
  // same middle slot regardless of its position in SIZE_VALUES, so the
  // last one (64) is never at risk of being clipped off an edge.
  const slotValues: Array<number | null> = [SIZE_VALUES[idx - 1] ?? null, SIZE_VALUES[idx] ?? null, SIZE_VALUES[idx + 1] ?? null]
  return (
    <div
      onClick={() => props.onSelect(side, section.id)}
      style={{
        borderRadius: 8,
        padding: 8,
        background: section.selected ? colors.accentWash : 'transparent',
        border: `1px solid ${section.invalidLoop ? colors.dangerSolid : section.selected ? 'oklch(0.60 0.135 280 / 0.5)' : 'transparent'}`,
        cursor: 'pointer',
        display: 'flex',
        flexDirection: 'column',
        gap: 6,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ fontFamily: FONT_MONO, fontSize: 11, fontWeight: 700, color: colors.textDim }}>{section.tag}</div>
        <button
          onClick={(e) => {
            e.stopPropagation()
            props.onRemove(side, section.id)
          }}
          title={T.mixTrainer.game4BoothMixer.quitarSeccion}
          style={{ ...iconBtn, color: 'oklch(0.40 0.012 250)', fontSize: 12, fontWeight: 700 }}
        >
          ✕
        </button>
      </div>

      <div style={{ width: CENTER_COL_WIDTH, margin: '0 auto', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
        <button
          onClick={(e) => {
            e.stopPropagation()
            props.onQStep(side, section.id, -1)
          }}
          style={iconBtn}
        >
          ◁
        </button>
        <div style={{ minWidth: 32, height: 32, padding: '0 4px', borderRadius: 6, background: colors.card, border: `1px solid ${colors.inputBorder}`, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: FONT_MONO, fontSize: 13, fontWeight: 700 }}>
          {section.q}
        </div>
        <button
          onClick={(e) => {
            e.stopPropagation()
            props.onQStep(side, section.id, 1)
          }}
          style={iconBtn}
        >
          ▷
        </button>
      </div>

      <div style={{ width: CENTER_COL_WIDTH, margin: '0 auto', display: 'flex', gap: 6, justifyContent: 'center' }}>
        {slotValues.map((v, i) => {
          const on = section.loopBeats != null && v != null && i === 1
          return (
            <div
              key={i}
              style={{
                width: 34,
                height: 26,
                flexShrink: 0,
                visibility: v == null ? 'hidden' : 'visible',
                borderRadius: 4,
                border: `1px solid ${on ? 'oklch(0.75 0.16 55)' : 'oklch(0.32 0.010 250)'}`,
                background: on ? 'oklch(0.32 0.010 250)' : 'oklch(0.22 0.010 250)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontFamily: FONT_MONO,
                fontSize: 13,
                fontWeight: 700,
                color: on ? 'oklch(0.98 0.006 60)' : 'oklch(0.45 0.01 250)',
              }}
            >
              {v}
            </div>
          )
        })}
      </div>
      {section.invalidLoop && <div style={{ textAlign: 'center', fontSize: 9, color: colors.danger }}>{T.mixTrainer.game4BoothMixer.sinLoopEnMain}</div>}

      <div style={{ background: 'oklch(0.07 0.006 250)', borderRadius: 8, padding: '10px 8px 6px', display: 'flex', alignItems: 'flex-start', justifyContent: 'center', gap: 10 }}>
        <LoopKnob seed={4} active={lit(4)} onTap={() => props.onLoopTap(side, section.id, 4)} />
        <LoopKnob seed={8} active={lit(8)} onTap={() => props.onLoopTap(side, section.id, 8)} />
      </div>
      {section.loopBeats != null && <div style={{ textAlign: 'center', fontFamily: FONT_MONO, fontSize: 9, color: colors.textDim }}>{loopLabel(section.loopBeats)}</div>}
    </div>
  )
}

export default function BoothMixer(props: Props) {
  const col = (side: 'A' | 'B', list: BoothSection[]): ReactNode => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10, ...(side === 'A' ? { borderRight: `1px solid ${HW_BORDER}`, paddingRight: 10 } : { paddingLeft: 10 }) }}>
      {list.map((s) => (
        <SectionCard key={s.id} side={side} section={s} props={props} />
      ))}
      <button
        onClick={() => props.onAdd(side)}
        title={T.mixTrainer.game4BoothMixer.agregarSeccion}
        style={{ width: 30, height: 30, borderRadius: '50%', border: `1px solid ${HW_BORDER}`, background: 'transparent', color: colors.textDim, fontSize: 14, cursor: 'pointer', alignSelf: 'center', fontFamily: 'inherit' }}
      >
        +
      </button>
    </div>
  )

  return (
    <div style={{ background: 'oklch(0.10 0.008 250)', border: `1px solid ${HW_BORDER}`, borderTop: `2px solid ${colors.accent}`, borderRadius: 12, padding: 16, display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 14 }}>
        <button onClick={props.onCyclePhase} style={iconBtn} title={T.mixTrainer.game4BoothMixer.cambiarEntrePreYPost}>◁</button>
        <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: '0.08em', color: colors.accent }}>{props.phaseLabel}</div>
        <button onClick={props.onCyclePhase} style={iconBtn} title={T.mixTrainer.game4BoothMixer.cambiarEntrePreYPost}>▷</button>
      </div>
      <div style={{ height: 1, background: HW_BORDER }} />

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr' }}>
        <div style={{ textAlign: 'center', paddingBottom: 8, borderRight: `1px solid ${HW_BORDER}`, minWidth: 0 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', padding: '0 6px' }}>{props.trackAName}</div>
          <div style={{ fontFamily: FONT_MONO, fontSize: 9, color: colors.textFaint, marginTop: 2 }}>{props.trackASummary}</div>
        </div>
        <div style={{ textAlign: 'center', paddingBottom: 8, minWidth: 0 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: colors.accent, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', padding: '0 6px' }}>{props.trackBName}</div>
          <div style={{ fontFamily: FONT_MONO, fontSize: 9, color: colors.textFaint, marginTop: 2 }}>{props.trackBSummary}</div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr' }}>
        {col('A', props.sectionsA)}
        {col('B', props.sectionsB)}
      </div>

      <div style={{ height: 1, background: HW_BORDER }} />
      <div style={{ fontSize: 9, fontWeight: 700, letterSpacing: '0.05em', color: colors.textFaint, textAlign: 'center' }}>{T.mixTrainer.game4BoothMixer.seccionesEmparejadas}</div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, justifyContent: 'center', minHeight: 26 }}>
        {props.connections.map((c) => (
          <button
            key={c.id}
            onClick={() => props.onRemoveConnection(c.id)}
            title={T.mixTrainer.game4BoothMixer.clicParaQuitar}
            style={{
              padding: '4px 10px',
              borderRadius: 999,
              background: c.consistent ? colors.accentWash : colors.dangerWash,
              border: `1px solid ${c.consistent ? 'oklch(0.60 0.135 280 / 0.4)' : colors.dangerSolid}`,
              fontFamily: FONT_MONO,
              fontSize: 11,
              fontWeight: 700,
              color: colors.text,
              cursor: 'pointer',
            }}
          >
            {c.label}
          </button>
        ))}
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <div style={{ height: 8, borderRadius: 3, background: colors.card, overflow: 'hidden' }}>
          <div style={{ height: '100%', width: `${props.structurePct}%`, background: props.structureConsistent ? colors.accent : colors.dangerSolid, transition: 'width 0.2s' }} />
        </div>
        <div style={{ fontFamily: FONT_MONO, fontSize: 10, textAlign: 'center', color: props.structureConsistent ? colors.textDim : colors.danger }}>{props.structureLabel}</div>
      </div>

      {props.messages.map((m) => (
        <div key={m} style={{ fontSize: 11, color: colors.danger, textAlign: 'center' }}>
          {m}
        </div>
      ))}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <button
          onClick={props.onMemoryTest}
          disabled={props.continueDisabled}
          style={{ height: 32, borderRadius: 6, border: `1px solid ${HW_BORDER}`, background: 'transparent', color: colors.textDim, fontSize: 11, fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit' }}
        >
          {props.memoryTestLabel}
        </button>
        <div style={{ display: 'flex', gap: 8 }}>
          <button onClick={props.onBack} style={{ height: 34, padding: '0 14px', borderRadius: 6, border: `1px solid ${colors.inputBorder}`, background: 'transparent', color: colors.text, fontSize: 12, fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit' }}>
            {T.mixTrainer.game4BoothMixer.volver}
          </button>
          <button
            onClick={props.onContinue}
            disabled={props.continueDisabled}
            style={{ flex: 1, height: 34, borderRadius: 6, border: 'none', background: colors.accent, color: colors.accentText, fontSize: 12, fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit' }}
          >
            {T.mixTrainer.game4BoothMixer.seguir}
          </button>
        </div>
      </div>
    </div>
  )
}
