// Small shared pieces of Preparar's screens, on theme.ts tokens.
import type { ButtonHTMLAttributes, CSSProperties, HTMLAttributes, ProgressHTMLAttributes, ReactNode } from 'react'
import { colors, dotEdge, FONT_MONO } from '../app/theme'
import { T } from '../texts'
import type { Progress } from './steps'

const base: CSSProperties = {
  display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 8, minHeight: 36, padding: '0 16px', borderRadius: 8,
  fontFamily: 'inherit', fontSize: 13, fontWeight: 700, cursor: 'pointer', border: `1px solid ${colors.buttonBorder}`, background: 'transparent', color: colors.text,
}
const primary: CSSProperties = { ...base, background: colors.lime, border: `1px solid ${colors.limeEdge}`, color: colors.onLime }
const off: CSSProperties = { ...base, color: colors.textFaint, background: colors.off, border: `1px solid ${colors.cardBorder}`, cursor: 'default' }

export const card: CSSProperties = { border: `1px solid ${colors.cardBorder}`, borderRadius: 12, background: colors.card, padding: '20px 22px', display: 'flex', flexDirection: 'column', gap: 16 }
export const dim: CSSProperties = { fontSize: 13, color: colors.textDim, lineHeight: 1.5 }
export const faint: CSSProperties = { fontSize: 12, color: colors.textFaint, lineHeight: 1.5 }

export function Button({ kind = 'plain', disabled, style, children, ...rest }: { kind?: 'plain' | 'primary' } & ButtonHTMLAttributes<HTMLButtonElement>) {
  const look = disabled ? off : kind === 'primary' ? primary : base
  return <button type="button" disabled={disabled} style={{ ...look, ...style }} {...rest}>{children}</button>
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd style={{ padding: '1px 6px', borderRadius: 5, border: `1px solid ${colors.buttonBorder}`, fontSize: 11, fontWeight: 600, fontFamily: FONT_MONO, background: colors.card, color: colors.textDim }}>{children}</kbd>
}

export function Headline({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <h2 data-headline style={{ margin: 0, fontSize: 22, lineHeight: 1.25, fontWeight: 800 }}>{title}</h2>
      {children && <p style={{ margin: 0, ...dim, fontSize: 14, maxWidth: '68ch' }}>{children}</p>}
    </div>
  )
}

/** Something is under way and PHA cannot know how far it is: the bar only says it is working. */
export function Bar(props: ProgressHTMLAttributes<HTMLProgressElement>) {
  return <progress aria-label={T.prepare.preparar.avance} style={{ width: '100%', height: 6, accentColor: colors.limeEdge }} {...props} />
}

/** One line that says what is under way, with its bar. */
export function Busy({ children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div role="status" style={{ display: 'flex', flexDirection: 'column', gap: 6, ...dim }} {...rest}>{children}<Bar /></div>
}

/** A big answer: what it is, its key, and what it does on this track. */
export function Answer({ label, keyName, effect, dot, busy, onClick, answer }: {
  label: string; keyName: string; effect?: string | undefined; dot?: string | undefined; busy: boolean; onClick: () => void; answer: string
}) {
  return (
    <button type="button" data-answer={answer} disabled={busy} onClick={onClick}
      style={{ flex: '1 1 220px', textAlign: 'left', padding: '14px 16px', borderRadius: 10, border: `1px solid ${colors.buttonBorder}`, background: colors.raised, color: busy ? colors.textFaint : colors.text, fontFamily: 'inherit', cursor: busy ? 'default' : 'pointer', display: 'flex', flexDirection: 'column', gap: 6 }}>
      <span style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, fontSize: 15, fontWeight: 800 }}>{label}<Kbd>{keyName}</Kbd></span>
      {effect && (
        <span data-answer-effect style={{ display: 'flex', alignItems: 'center', gap: 8, ...dim }}>
          {dot && <span aria-hidden="true" style={{ flex: 'none', width: 10, height: 10, borderRadius: 3, background: dot, boxShadow: dotEdge }} />}
          {effect}
        </span>
      )}
    </button>
  )
}

function StepIcon({ done, now }: { done: boolean; now: boolean }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" style={{ flex: 'none' }}>
      {done ? (
        <>
          <circle cx="8" cy="8" r="8" fill={colors.stepDone} />
          <path d="M4.5 8.2l2.4 2.4 4.6-5" fill="none" stroke={colors.bg} strokeWidth="2" />
        </>
      ) : (
        <circle cx="8" cy="8" r="7" fill="none" stroke={now ? colors.text : colors.buttonBorder} strokeWidth="2" />
      )}
      {now && <circle cx="8" cy="8" r="3" fill={colors.text} />}
    </svg>
  )
}

/** Analizado (or Grilla) · Secciones · Dudas · Escrito, with the current one marked. */
export function StepBar({ progress }: { progress: Progress }) {
  const t = T.prepare.preparar
  const grid = progress.step === 'grilla'
  const current: Record<Progress['step'], number> = {
    importar: 0, analizar: 0, sin_analisis: 0, preparando: 0, abrir: 0, grilla: 0, error: 0, secciones: 1, compas: 2, frase: 2, voz: 2, cues: 2,
    manual: 3, revisar: 3, escribir: 3, completo: -1,
  }
  const at = current[progress.step]
  const d = progress.done
  const steps = [
    { label: grid ? t.pasoGrilla : t.pasoAnalizado, done: d.analizado && !grid },
    { label: t.pasoSecciones, done: d.secciones },
    { label: t.pasoDudas, done: d.dudas && d.secciones },
    { label: t.pasoEscrito, done: d.escrito && d.secciones },
  ]
  return (
    <ol data-step-bar aria-label={t.pasosDeEsteTrack} style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 8 }}>
      {steps.map((s, i) => {
        const now = i === at
        return (
          <li key={s.label} data-step={i} data-state={now ? 'current' : s.done ? 'done' : 'pending'} aria-current={now ? 'step' : undefined}
            style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: 13, fontWeight: now ? 800 : 600, color: now || s.done ? colors.text : colors.textFaint }}>
            <span style={{ height: 4, borderRadius: 2, background: now ? colors.text : s.done ? colors.stepDone : colors.rail }} />
            <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><StepIcon done={s.done && !now} now={now} />{s.label}</span>
          </li>
        )
      })}
    </ol>
  )
}

/** The four little segments of a list row. */
export function Segments({ progress }: { progress: Progress }) {
  const d = progress.done
  const hechos = [d.analizado, d.secciones, d.dudas && d.secciones, d.escrito && d.secciones]
  return (
    <span role="img" aria-label={T.prepare.preparar.pasosHechos(hechos.filter(Boolean).length)} style={{ display: 'flex', gap: 4 }}>
      {hechos.map((h, i) => <span key={i} style={{ width: 24, height: 6, borderRadius: 3, background: h ? colors.stepDone : colors.rail }} />)}
    </span>
  )
}
