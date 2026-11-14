// Review's "Editar cuadraturas" detail card: one quadrature, its colour as the analysis measured it and a mini player
// of exactly that quadrature. READ-ONLY (quality gate, 2026-11-13): the old "¿De qué color es?" picker marked
// voice answers that went to the retired vocal-answer / vocal-batch-answer endpoints (disabled server-side since
// 2026-11-02), so that action could never work and was removed. Nothing here writes anything.
//
// 2026-10-09 (rediseño de Review, paso 2): rendered INLINE under the waveform in "Corregir cues" (the `inline`
// prop), never as a full-screen modal covering it - the modal variant below is kept only for whatever else might
// still reach this component unchanged.
import { useContext, useEffect, useRef } from 'react'
import { colors, buttonSmall } from '../app/theme'
import ScrubbablePlayer, { type ScrubbablePlayerHandle } from './ScrubbablePlayer'
import { AudioExclusivityContext } from './audioExclusivity'
import { clipUrl } from './vocalLogic'
import { COLOR_ES, bitsText, type PreviewQuadrature, type QuadratureInfo } from './editModeLogic'
import { formatMs } from './reviewLogic'

export default function QuadratureEditor({ quadrature, info, positionLabel, colorHex, onClose, inline = false }: {
  quadrature: PreviewQuadrature
  info: QuadratureInfo
  /** "Compás 33 · pulso 1 → Compás 41 · pulso 1" on the Rekordbox grid. */
  positionLabel: string
  colorHex: (label: string | null) => string
  onClose: () => void
  /** Renders as a plain inline card under the waveform instead of a full-screen modal - "Corregir cues"'s edit
   * mode (2026-10-09); omitted/false keeps the original modal look for any other caller. */
  inline?: boolean
}) {
  const playerRef = useRef<ScrubbablePlayerHandle>(null)
  const exclusivity = useContext(AudioExclusivityContext)
  const id = `edit:${info.contentId}:${quadrature.quadrature}`
  useEffect(() => {
    if (!exclusivity) return
    exclusivity.register(id, () => playerRef.current?.pause())
    return () => exclusivity.unregister(id)
  }, [exclusivity, id])
  useEffect(() => {
    if (inline) return // Escape-closes is a modal convention; an inline card has nothing modal to escape from
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose, inline])

  const colorLabel = quadrature.colorLabel
  const body = (
    <div onClick={inline ? undefined : (e) => e.stopPropagation()} style={{ background: colors.card, border: `1px solid ${colors.inputBorder}`, borderRadius: 10, padding: inline ? 14 : 18, width: inline ? undefined : 'min(520px, 92vw)', display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 14 }}>Cuadratura {quadrature.quadrature}</div>
          <div style={{ fontSize: 11, color: colors.textFaint }}>{positionLabel} <span>({formatMs(quadrature.startMs)} – {formatMs(quadrature.endMs)})</span></div>
        </div>

        <div>
          <ScrubbablePlayer
            ref={playerRef}
            src={clipUrl({ contentId: info.contentId, quadrature: quadrature.quadrature }, 0)}
            duration={Math.max(0, (quadrature.analyzerEndMs - quadrature.analyzerStartMs) / 1000)}
            onPlayingChange={(playing) => { if (playing) exclusivity?.notifyPlaying(id) }}
          />
          <div style={{ fontSize: 10.5, color: colors.textFaint, marginTop: 4 }}>Solo esta cuadratura, tal como la midió el análisis.</div>
        </div>

        <div data-testid="quadrature-color" style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
          <span style={{ width: 16, height: 16, borderRadius: 4, flex: 'none', background: colorHex(colorLabel) }} />
          <span>
            <b>{colorLabel ? COLOR_ES[colorLabel] ?? colorLabel : 'Sin color'}</b>
            <span style={{ display: 'block', color: colors.textDim, fontSize: 10.5 }}>{bitsText(quadrature.stateBits, info.scheme)}</span>
          </span>
        </div>
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button style={{ ...buttonSmall, background: colors.accent, color: colors.accentText }} onClick={onClose}>Listo</button>
        </div>
    </div>
  )
  if (inline) return body
  return (
    <div role="dialog" aria-modal="true" data-quadrature-editor={quadrature.quadrature} onClick={onClose}
      style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
      {body}
    </div>
  )
}
