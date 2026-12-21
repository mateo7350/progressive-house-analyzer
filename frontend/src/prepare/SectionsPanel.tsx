// "Secciones" mode of the "Corregir cues" waveform: the 4 transitions between the 5 energy sections as 4 slots in a FIXED order.
// This is only the slots and the buttons; the waveform itself (CDJWaveform/CDJOverview inside ReviewSection's Timeline) is untouched -
// the bands and the transition lines are drawn on it by Timeline from the same draft this panel edits.
//
// A mark is ALWAYS taken from the player's position (the white line), never from a click on a rail: the full-track rail is ~50 px for the
// whole track, so a click there is off by several seconds and could land in the wrong 8-bar block. A click on that rail only MOVES the player.
import { useEffect } from 'react'
import { colors } from '../app/theme'
import {
  SECTION_TRANSITIONS, mmSs, sectionOrderErrors, sectionsComplete, sectionsHaveOrderError, barAtMs,
  type SectionDraft, type SectionTipo,
} from './reviewLogic'
import { T } from '../texts'

const btn = { background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 6, padding: '4px 9px', fontSize: 12, cursor: 'pointer', color: colors.text } as const
const btnOff = { ...btn, opacity: 0.45, cursor: 'not-allowed' } as const

export interface SectionsPanelProps {
  draft: SectionDraft
  selected: number
  grid: Array<[number, number]>
  /** Where the white line is now, ms (whole-track time). */
  playheadMs: number
  /** Why marking is not possible right now (no blocks yet, still loading), or null. */
  unavailable: string | null
  message: string | null
  /** A mark that landed too close to another one: it is not placed until confirmed. */
  confirmText: string | null
  onConfirmMark: () => void
  onCancelMark: () => void
  saving: boolean
  result: string | null
  hasNext: boolean
  /** Marks that are not saved yet (the marks are a draft until "Guardar secciones"). */
  dirty: boolean
  onSelect: (i: number) => void
  onMark: (i: number) => void
  onNoExiste: (i: number) => void
  onClear: (i: number) => void
  onJump8Bars: (dir: -1 | 1) => void
  onTogglePlay: () => void
  onSave: (andNext: boolean) => void
  onClose: () => void
}

/** Keyboard (only while this panel is mounted = only in "Secciones" mode): Space play/pause, ←/→ jump 8 bars, 1-4 mark the slot at the
 * player position, N = this track does not have the selected transition, Enter = save and go to the next track. Typing in a field is never hijacked. */
function useSectionKeys(p: SectionsPanelProps): void {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return
      if (e.ctrlKey || e.metaKey || e.altKey) return
      if (e.key === ' ') { e.preventDefault(); p.onTogglePlay() }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); p.onJump8Bars(-1) }
      else if (e.key === 'ArrowRight') { e.preventDefault(); p.onJump8Bars(1) }
      else if (e.key >= '1' && e.key <= '4') { e.preventDefault(); p.onMark(Number(e.key) - 1) }
      else if (e.key === 'Escape' && p.confirmText) { e.preventDefault(); p.onCancelMark() }
      else if (e.key === 'n' || e.key === 'N') { e.preventDefault(); p.onNoExiste(p.selected) }
      else if (e.key === 'Enter') {
        if (t && t.tagName === 'BUTTON') return // Enter on a focused button presses that button
        e.preventDefault(); if (canSave(p)) p.onSave(true)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
}

const canSave = (p: SectionsPanelProps): boolean => sectionsComplete(p.draft) && !sectionsHaveOrderError(p.draft) && !p.saving && !p.confirmText

export default function SectionsPanel(p: SectionsPanelProps) {
  useSectionKeys(p)
  const errors = sectionOrderErrors(p.draft)
  const orderBad = sectionsHaveOrderError(p.draft)
  return (
    <div data-sections-panel style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 8, padding: 10, marginBottom: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8, marginBottom: 6 }}>
        <b style={{ fontSize: 12.5 }}>{T.prepare.sectionsPanel.seccionesDeEnergia}</b>
        <button style={btn} onClick={p.onClose} title={T.prepare.sectionsPanel.volverALaFormaDe}>{T.prepare.sectionsPanel.salirDeSecciones}</button>
      </div>
      <div style={{ fontSize: 11.5, color: colors.textDim, marginBottom: 8 }}>
        {T.prepare.sectionsPanel.poneLaLineaBlancaDonde}
        {' '}{T.prepare.sectionsPanel.atajos}<b>{T.prepare.sectionsPanel.espacio}</b>{T.prepare.sectionsPanel.reproducirPausar}<b>←</b>/<b>→</b>{T.prepare.sectionsPanel.t8Compases}<b>1</b>–<b>4</b>{T.prepare.sectionsPanel.marcar}<b>{T.prepare.sectionsPanel.n2}</b>{T.prepare.sectionsPanel.noLaTiene2}<b>{T.prepare.sectionsPanel.enter2}</b>{T.prepare.sectionsPanel.guardarYPasarAlSiguiente}
      </div>
      {p.unavailable && <div style={{ fontSize: 11.5, color: colors.warn, marginBottom: 6 }}>{p.unavailable}</div>}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 8 }}>
        {SECTION_TRANSITIONS.map((tr, i) => {
          const s = p.draft[tr.tipo as SectionTipo]
          const err = errors[tr.tipo as SectionTipo]
          const value = s.status === 'sin_marcar' ? T.prepare.sectionsPanel.sinMarcar : s.status === 'no_existe' ? T.prepare.sectionsPanel.esteTemaNoLaTiene : T.prepare.sectionsPanel.compas(mmSs(s.ms / 1000), barAtMs(p.grid, s.ms) ?? '?')
          return (
            <div key={tr.tipo} data-section-slot={tr.tipo} data-status={s.status} onClick={() => p.onSelect(i)}
              style={{ border: `1px solid ${err ? colors.danger : p.selected === i ? colors.accent : colors.cardBorder}`, background: err ? colors.dangerWash : colors.card, borderRadius: 8, padding: '7px 9px' }}>
              <div style={{ fontSize: 11.5, color: colors.textDim }}><b style={{ color: colors.text }}>{i + 1}</b> · {tr.label}</div>
              <div data-section-value style={{ fontWeight: 700, fontSize: 13, margin: '2px 0 4px' }}>{value}</div>
              {err && <div data-section-error style={{ fontSize: 11.5, color: colors.danger, marginBottom: 4 }}>{err}</div>}
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                <button disabled={!!p.unavailable} style={p.unavailable ? btnOff : btn} onClick={(ev) => { ev.stopPropagation(); p.onMark(i) }} title={T.prepare.sectionsPanel.marcarAcaDondeEstaLa}>{T.prepare.sectionsPanel.marcarAca}<span style={{ opacity: 0.6 }}>[{i + 1}]</span></button>
                <button style={btn} onClick={(ev) => { ev.stopPropagation(); p.onNoExiste(i) }} title={T.prepare.sectionsPanel.esteTemaNoTieneEsa}>{T.prepare.sectionsPanel.noLaTiene}<span style={{ opacity: 0.6 }}>{T.prepare.sectionsPanel.n}</span></button>
                {s.status !== 'sin_marcar' && <button style={btn} onClick={(ev) => { ev.stopPropagation(); p.onClear(i) }}>{T.prepare.sectionsPanel.quitar}</button>}
              </div>
            </div>
          )
        })}
      </div>
      {p.confirmText && (
        <div data-section-confirm role="alertdialog" aria-label={T.prepare.sectionsPanel.marcasMuyJuntas} style={{ marginTop: 8, fontSize: 12.5, fontWeight: 600, color: colors.warn, background: colors.warnWash, padding: '6px 9px', borderRadius: 6, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <span>{p.confirmText}</span>
          <button data-section-confirm-yes style={btn} onClick={p.onConfirmMark}>{T.prepare.sectionsPanel.siMarcarAhi}</button>
          <button data-section-confirm-no style={btn} onClick={p.onCancelMark}>{T.prepare.sectionsPanel.no}<span style={{ opacity: 0.6 }}>{T.prepare.sectionsPanel.esc}</span></button>
        </div>
      )}
      {p.message && <div data-section-landed role="status" style={{ marginTop: 8, fontSize: 12.5, fontWeight: 600, color: colors.text, background: colors.accentWash, padding: '6px 9px', borderRadius: 6 }}>{p.message}</div>}
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 8, flexWrap: 'wrap' }}>
        <button data-sections-save disabled={!canSave(p)} style={canSave(p) ? { ...btn, background: colors.accent, color: colors.accentText, border: `1px solid ${colors.accent}` } : btnOff}
          onClick={() => p.onSave(false)} title={orderBad ? T.prepare.sectionsPanel.hayUnaMarcaQueRompe : !sectionsComplete(p.draft) ? T.prepare.sectionsPanel.marcaODescartaLas4 : T.prepare.sectionsPanel.guardaLas4JuntasY}>
          {p.saving ? T.prepare.sectionsPanel.guardandoYRecalculando : T.prepare.sectionsPanel.guardarSecciones}
        </button>
        {p.hasNext && (
          <button data-sections-save-next disabled={!canSave(p)} style={canSave(p) ? btn : btnOff} onClick={() => p.onSave(true)} title={T.prepare.sectionsPanel.guardaLas4YPasa}>
            {T.prepare.sectionsPanel.guardarYSiguienteTema}{!p.saving && <span style={{ opacity: 0.7 }}>{T.prepare.sectionsPanel.enter}</span>}
          </button>
        )}
        <span style={{ fontSize: 11.5, color: orderBad ? colors.danger : colors.textFaint }}>
          {orderBad ? T.prepare.sectionsPanel.unaMarcaRompeElOrden : sectionsComplete(p.draft) ? T.prepare.sectionsPanel.seGuardanLas4Juntas : T.prepare.sectionsPanel.faltanTransicionesPorMarcarO}
        </span>
        {p.dirty && <span data-sections-draft style={{ fontSize: 11.5, color: colors.warn, fontWeight: 600 }}>{T.prepare.sectionsPanel.borradorEstasMarcasNoEstan}</span>}
      </div>
      {p.result && <div data-sections-result role="status" style={{ marginTop: 8, fontSize: 12, color: colors.good, fontWeight: 600 }}>{p.result}</div>}
    </div>
  )
}
