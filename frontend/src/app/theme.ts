// Shared style tokens for the new app shell (Library/Discover/Prepare/
// Settings). Matches the dark theme already used throughout the
// dj-ui/mix-trainer layer (bg #0d0e11, card #171c26, border #2a3242, accent
// #3b7fd9) so the new shell reads as the same product, not a redesign.
// The Trainer itself never imports from here - it keeps its own inline
// styles untouched.
import type { CSSProperties } from 'react'

export const colors = {
  bg: '#0d0e11',
  card: '#12151b',
  cardBorder: '#22262f',
  cardBorderHover: '#2f3540',
  inputBg: '#1a1d24',
  inputBorder: '#2a2e37',
  text: '#e8e8ea',
  textDim: '#8b8f97',
  textFaint: '#5f636b',
  accent: '#3b7fd9',
  accentText: '#ffffff',
  danger: '#e05555',
  warn: '#d9a94d',
  good: '#4ee08a',
  computed: '#5b9fe0',
  approved: '#d9a94d',
  written: '#4ee08a',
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
// Discover, Prepare, Settings), centered - deliberately so navigating
// between sections and the Trainer (which centers its own content around
// 640-1500px) doesn't feel like jumping between two different apps. The
// Trainer's own wrapper is intentionally left unconstrained (it needs the
// full remaining width for the two-deck game layouts) - see AppShell.tsx.
export const CONTENT_MAX_WIDTH = 1360

export const cardStyle: CSSProperties = {
  background: colors.card,
  border: `1px solid ${colors.cardBorder}`,
  borderRadius: 6,
}

export const pageStyle: CSSProperties = {
  minHeight: '100%',
  background: colors.bg,
  fontFamily: 'Helvetica,Arial,sans-serif',
  color: colors.text,
  boxSizing: 'border-box',
}

export const pageContentStyle: CSSProperties = {
  maxWidth: CONTENT_MAX_WIDTH,
  margin: '0 auto',
  padding: '30px 36px 48px',
  boxSizing: 'border-box',
}

export const buttonPrimary: CSSProperties = {
  background: colors.accent,
  border: 'none',
  color: '#fff',
  fontWeight: 600,
  fontSize: 12.5,
  letterSpacing: 0.3,
  padding: '10px 20px',
  borderRadius: 4,
  cursor: 'pointer',
}

export const buttonSecondary: CSSProperties = {
  background: 'transparent',
  border: `1px solid ${colors.inputBorder}`,
  color: colors.text,
  fontWeight: 600,
  fontSize: 12.5,
  letterSpacing: 0.3,
  padding: '10px 20px',
  borderRadius: 4,
  cursor: 'pointer',
}

export const buttonDisabled: CSSProperties = {
  background: 'transparent',
  border: `1px solid ${colors.inputBorder}`,
  color: colors.textFaint,
  fontWeight: 600,
  fontSize: 12.5,
  letterSpacing: 0.3,
  padding: '10px 20px',
  borderRadius: 4,
  cursor: 'not-allowed',
}

export const inputStyle: CSSProperties = {
  background: colors.inputBg,
  border: `1px solid ${colors.inputBorder}`,
  color: colors.text,
  fontSize: 13,
  padding: '9px 11px',
  borderRadius: 4,
  width: '100%',
  boxSizing: 'border-box',
}
