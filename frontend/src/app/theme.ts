// Shared style tokens for the app shell (Library/Discover/Prepare/
// Settings/Mix Trainer chrome). Source of truth: the Claude Design export
// "Visual System.dc.html" (design-export-v1) - dark neutral surfaces on one
// indigo accent, oklch(0.60 0.135 280). Waveform/CDJ visuals are NOT part
// of this system: they stay owned by src/dj-ui/ (frozen).
import type { CSSProperties } from 'react'

export const FONT_UI = "'Manrope', Helvetica, Arial, sans-serif"
export const FONT_MONO = "'JetBrains Mono', ui-monospace, Consolas, monospace"

export const colors = {
  bg: 'oklch(0.16 0.012 250)',
  sidebar: 'oklch(0.165 0.013 250)',
  card: 'oklch(0.19 0.013 250)',
  raised: 'oklch(0.23 0.014 250)',
  overlay: 'oklch(0.27 0.016 250)',
  cardBorder: 'oklch(0.30 0.014 250)',
  cardBorderHover: 'oklch(0.36 0.016 250)',
  divider: 'oklch(0.24 0.014 250)',
  rowDivider: 'oklch(0.20 0.013 250)',
  inputBg: 'oklch(0.14 0.012 250)',
  inputBorder: 'oklch(0.36 0.016 250)',
  text: 'oklch(0.95 0.006 60)',
  textDim: 'oklch(0.68 0.01 250)',
  textFaint: 'oklch(0.52 0.012 250)',
  accent: 'oklch(0.60 0.135 280)',
  accentHover: 'oklch(0.68 0.135 280)',
  accentText: 'oklch(0.98 0.01 280)',
  accentWash: 'oklch(0.60 0.135 280 / 0.16)',
  danger: 'oklch(0.72 0.12 25)',
  dangerSolid: 'oklch(0.60 0.12 25)',
  dangerWash: 'oklch(0.60 0.12 25 / 0.16)',
  warn: 'oklch(0.70 0.11 80)',
  warnWash: 'oklch(0.66 0.11 80 / 0.18)',
  good: 'oklch(0.68 0.10 150)',
  goodSolid: 'oklch(0.55 0.10 150)',
  goodWash: 'oklch(0.60 0.10 150 / 0.18)',
  neutralWash: 'oklch(0.50 0.006 250 / 0.16)',
  computed: 'oklch(0.68 0.135 280)',
  approved: 'oklch(0.70 0.11 80)',
  written: 'oklch(0.68 0.10 150)',
}

export const REKORDBOX_COLOR_HEX: Record<string, string> = {
  pink: '#ff5cb3',
  red: '#ff5c5c',
  orange: '#ff8c1a',
  yellow: '#ffd166',
  green: '#4ee08a',
  aqua: '#3fd4d4',
  blue: '#3b7fd9',
  purple: '#b06cf2',
}

// One shared content width for every non-Trainer section (Library,
// Discover, Prepare, Settings), centered. The Trainer's own wrapper is
// intentionally left unconstrained - see AppShell.tsx.
export const CONTENT_MAX_WIDTH = 1360

export const cardStyle: CSSProperties = {
  background: colors.card,
  border: `1px solid ${colors.cardBorder}`,
  borderRadius: 10,
}

export const pageStyle: CSSProperties = {
  minHeight: '100%',
  background: colors.bg,
  fontFamily: FONT_UI,
  color: colors.text,
  boxSizing: 'border-box',
}

export const pageContentStyle: CSSProperties = {
  maxWidth: CONTENT_MAX_WIDTH,
  margin: '0 auto',
  padding: '28px 32px 48px',
  boxSizing: 'border-box',
}

// Shared duration/easing tokens - motion.css owns anything that needs real CSS
// (pseudo-classes, @keyframes); this is for inline `transition` strings so a style
// swap driven by React state (active tab, disabled -> enabled, etc.) animates instead
// of snapping.
export const motion = {
  fast: '120ms',
  base: '150ms',
  slow: '220ms',
  ease: 'cubic-bezier(0.16, 1, 0.3, 1)',
}

const buttonBase: CSSProperties = {
  height: 36,
  padding: '0 16px',
  borderRadius: 6,
  fontFamily: FONT_UI,
  fontSize: 13,
  cursor: 'pointer',
  boxSizing: 'border-box',
  transition: `background ${motion.base} ${motion.ease}, border-color ${motion.base} ${motion.ease}, color ${motion.base} ${motion.ease}`,
}

export const buttonPrimary: CSSProperties = {
  ...buttonBase,
  background: colors.accent,
  border: 'none',
  color: colors.accentText,
  fontWeight: 700,
}

export const buttonSecondary: CSSProperties = {
  ...buttonBase,
  background: 'transparent',
  border: `1px solid ${colors.inputBorder}`,
  color: colors.text,
  fontWeight: 600,
}

export const buttonGhost: CSSProperties = {
  ...buttonBase,
  background: 'transparent',
  border: 'none',
  color: colors.textDim,
  fontWeight: 600,
  padding: '0 12px',
}

export const buttonDisabled: CSSProperties = {
  ...buttonBase,
  background: 'transparent',
  border: `1px solid ${colors.cardBorder}`,
  color: colors.textFaint,
  fontWeight: 600,
  cursor: 'not-allowed',
}

// Consolidates the six near-identical ad hoc `smallBtn` literals that used to be
// copy-pasted across BatchAnalyzeDialog/DeleteTrackDialog/BatchDeleteDialog/
// ReviewSection/VocalSection/UnanalyzedTracksSection.
export const buttonSmall: CSSProperties = {
  ...buttonSecondary,
  padding: '3px 8px',
  fontSize: 11,
}

export const inputStyle: CSSProperties = {
  background: colors.inputBg,
  border: `1px solid ${colors.cardBorder}`,
  color: colors.text,
  fontFamily: FONT_UI,
  fontSize: 13,
  height: 36,
  padding: '0 12px',
  borderRadius: 6,
  width: '100%',
  boxSizing: 'border-box',
  transition: `border-color ${motion.base} ${motion.ease}`,
}

// Segmented control (design 04): dark track, accent pill for the active item.
export const segmentedTrack: CSSProperties = {
  display: 'inline-flex',
  background: colors.card,
  borderRadius: 8,
  padding: 3,
  gap: 2,
}

export function segmentedItem(active: boolean): CSSProperties {
  return {
    padding: '7px 14px',
    borderRadius: 6,
    border: 'none',
    cursor: 'pointer',
    fontFamily: FONT_UI,
    fontSize: 12,
    fontWeight: 700,
    background: active ? colors.accent : 'transparent',
    color: active ? colors.accentText : colors.textDim,
    transition: `background ${motion.base} ${motion.ease}, color ${motion.base} ${motion.ease}`,
  }
}

// Small pill (status / price): tinted wash + matching text.
export function pillStyle(wash: string, color: string): CSSProperties {
  return {
    display: 'inline-flex',
    padding: '3px 9px',
    borderRadius: 999,
    fontSize: 11,
    fontWeight: 700,
    background: wash,
    color,
    whiteSpace: 'nowrap',
  }
}

export const tagStyle: CSSProperties = {
  padding: '2px 7px',
  borderRadius: 4,
  background: colors.raised,
  color: colors.textDim,
  fontSize: 10,
  fontWeight: 600,
}
