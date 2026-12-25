// Shared style tokens of the whole app, and the ONLY place where an interface colour is written (a test holds that).
// Two modes, the same names in both: components use `colors.x` (a CSS variable) and never ask which mode is on - the
// mode is one attribute on <html>, set before the first paint (vite.config.ts injects themeCss() and themeBootScript
// into app.html) and changed by applyTheme. Waveform/CDJ visuals are NOT part of this system: they stay owned by
// src/dj-ui/ (frozen) and look the same in both modes.
import type { CSSProperties } from 'react'

export const FONT_UI = "'Manrope', Helvetica, Arial, sans-serif"
export const FONT_MONO = "'JetBrains Mono', ui-monospace, Consolas, monospace"

const dark = {
  bg: '#101010',
  card: '#181818', // panel
  raised: '#1d1d1d', // foot of a panel
  selected: '#282828',
  overlay: '#232323', // floating menu
  hover: '#292929',
  divider: '#272727', // thin line
  cardBorder: '#2e2e2e',
  buttonBorder: '#474747',
  checkBorder: '#7c7c7c',
  rail: '#343434', // bars and ticks not reached
  stepDone: '#8c8c8c',
  textFaint: '#a0a0a0', // soft text
  textDim: '#bdbdbd', // secondary text
  text: '#f2f2f2', // text, focus and current step
  off: '#242424', // disabled button
  // Lima: only the main button, a ticked box, the chosen option, a progress bar, the "done" tick and the logo.
  // Never a text colour, never a cue, loop or waveform colour.
  lime: '#c8f031',
  limeHover: '#d8fa5c',
  limeEdge: '#c8f031', // borders and bars
  onLime: '#141414',
  stripBase: 'transparent', // under a colour strip
  stripEmpty: '#343434', // the part of a strip with no colour
  dotEdge: 'transparent', // around a colour dot
  onArtwork: '#ffffff', // over a cover picture, the same in both modes
  artworkScrim: 'rgba(0,0,0,0.55)',
  scrim: 'rgba(0,0,0,0.6)', // behind a dialog
  shadow: 'rgba(0,0,0,0.45)',
}
export type ColorName = keyof typeof dark
const light: Record<ColorName, string> = {
  bg: '#f1f1f1',
  card: '#ffffff',
  raised: '#f7f7f7',
  selected: '#e1e1e1',
  overlay: '#ffffff',
  hover: '#ececec',
  divider: '#e4e4e4',
  cardBorder: '#d2d2d2',
  buttonBorder: '#a6a6a6',
  checkBorder: '#767676',
  rail: '#d6d6d6',
  stepDone: '#7d7d7d',
  textFaint: '#5f5f5f',
  textDim: '#474747',
  text: '#161616',
  off: '#ebebeb',
  lime: '#c8f031',
  limeHover: '#bbe224',
  limeEdge: '#7b9512',
  onLime: '#141414',
  stripBase: '#161616', // yellow is not visible on white
  stripEmpty: '#161616',
  dotEdge: '#161616',
  onArtwork: '#ffffff',
  artworkScrim: 'rgba(0,0,0,0.55)',
  scrim: 'rgba(0,0,0,0.35)',
  shadow: 'rgba(0,0,0,0.18)',
}

export type ThemeMode = 'dark' | 'light'
export const PALETTES: Record<ThemeMode, Record<ColorName, string>> = { dark, light }

export const colors = Object.fromEntries(Object.keys(dark).map((name) => [name, `var(--pha-${name})`])) as Record<ColorName, string>

const THEME_STORAGE_KEY = 'pha.theme'

/** The stylesheet that gives the variables their value in each mode. */
export function themeCss(): string {
  const vars = (p: Record<ColorName, string>): string => Object.entries(p).map(([name, value]) => `--pha-${name}:${value};`).join('')
  return `:root{color-scheme:dark;${vars(dark)}--pha-tap:${timing.tap};--pha-base:${timing.base};--pha-explain:${timing.explain};--pha-ease:${timing.ease};}:root[data-theme="light"]{color-scheme:light;${vars(light)}}`
    + 'body{margin:0;background:var(--pha-bg);color:var(--pha-text)}'
    + ':root.pha-no-anim *{transition-duration:0s!important}'
}

/** Runs in <head>, before anything is painted: the saved mode is on from the first frame. */
export const themeBootScript = `try{if(localStorage.getItem('${THEME_STORAGE_KEY}')==='light')document.documentElement.dataset.theme='light'}catch(e){}`

export function readTheme(): ThemeMode {
  return document.documentElement.dataset.theme === 'light' ? 'light' : 'dark'
}

/** Changes the mode at once: nothing is reloaded or re-mounted, and no transition is played. */
export function applyTheme(mode: ThemeMode): void {
  const root = document.documentElement
  root.classList.add('pha-no-anim')
  if (mode === 'light') root.dataset.theme = 'light'
  else delete root.dataset.theme
  void root.offsetHeight // the new colours are computed with transitions off
  requestAnimationFrame(() => root.classList.remove('pha-no-anim'))
  try { localStorage.setItem(THEME_STORAGE_KEY, mode) } catch { /* private window: the mode lasts until reload */ }
}

/** Markers drawn ON the waveforms (always on black, the same in both modes): the canvas needs literal values. */
export const waveMarker = {
  position: '#ffffff', // where the audio is, and what was clicked
  focus: '#ffffff', // the stretch being asked about
  section: '#e9ebee',
  sectionEdge: '#0b0d0f',
  onSectionLight: '#15181c',
  onSectionDark: '#f3f4f6',
  audible: 'oklch(0.70 0.11 80)', // where sound starts
  pivot: '#22ff66',
  ideal: '#ff36e0',
  close: '#ff8c1a',
  pairA: '#00e5ff',
  pairB: '#ff3d1f',
  reference: 'rgba(110,210,225,0.92)', // the reference cue of a question, and its quieter pulses
  pulse: 'rgba(110,210,225,0.32)',
  wave: '#0a53ff', // the low band, and the black behind every waveform (only to draw the Apariencia previews)
  black: '#050607',
}
/** The greys of the section strip: Intro, Build Up, Main, Build Down, Outro. */
export const SECTION_GREY = ['#c9c9c9', '#8e8e8e', '#555555', '#8e8e8e', '#c9c9c9'] as const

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
const CONTENT_MAX_WIDTH = 1360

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

/** A colour dot (cue, rating, loop colour): its edge keeps yellow visible on a light background. */
export const dotEdge = `0 0 0 1px ${colors.dotEdge}`

export const pageContentStyle: CSSProperties = {
  maxWidth: CONTENT_MAX_WIDTH,
  margin: '0 auto',
  padding: '28px 32px 48px',
  boxSizing: 'border-box',
}

// The only durations and curve of the app: 100 ms on a press; 220 ms to open, close, enter and leave; 420 ms only when
// a cue moves to show a change. motion.css reads them as --pha-tap, --pha-base, --pha-explain and --pha-ease.
export const timing = { tap: '100ms', base: '220ms', explain: '420ms', ease: 'cubic-bezier(.2,0,0,1)' }

export const transitionOf = (...properties: string[]): string => properties.map((p) => `${p} ${timing.base} ${timing.ease}`).join()

const buttonBase: CSSProperties = {
  height: 36,
  padding: '0 16px',
  borderRadius: 6,
  fontFamily: FONT_UI,
  fontSize: 13,
  cursor: 'pointer',
  boxSizing: 'border-box',
  transition: transitionOf('background', 'border-color', 'color'),
}

export const buttonPrimary: CSSProperties = {
  ...buttonBase,
  background: colors.lime,
  border: `1px solid ${colors.limeEdge}`,
  color: colors.onLime,
  fontWeight: 700,
}

export const buttonSecondary: CSSProperties = {
  ...buttonBase,
  background: 'transparent',
  border: `1px solid ${colors.buttonBorder}`,
  color: colors.text,
  fontWeight: 600,
}

export const buttonDisabled: CSSProperties = {
  ...buttonBase,
  background: colors.off,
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
  background: colors.card,
  border: `1px solid ${colors.checkBorder}`,
  color: colors.text,
  fontFamily: FONT_UI,
  fontSize: 13,
  height: 36,
  padding: '0 12px',
  borderRadius: 6,
  width: '100%',
  boxSizing: 'border-box',
  transition: transitionOf('border-color'),
}

// Segmented control: the chosen option is a filled Lima pill.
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
    background: active ? colors.lime : 'transparent',
    color: active ? colors.onLime : colors.textDim,
    transition: transitionOf('background', 'color'),
  }
}

// Small pill (status / price).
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
  background: colors.selected,
  color: colors.textDim,
  fontSize: 10,
  fontWeight: 600,
}
