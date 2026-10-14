// Review's "Editar cuadraturas" colour picker: one quadrature, its 8 possible colours and a mini player of exactly
// that quadrature. Picking a colour only MARKS answers (voice / melody / rhythm) as a local draft - nothing is
// sent until the global "Aplicar" button, and nothing here writes to Rekordbox.
//
// 2026-10-09 (rediseño de Review, paso 2): rendered INLINE under the waveform in "Corregir cues" now (the `inline`
// prop), never as a full-screen modal covering it - the modal variant below is kept only for whatever else might
// still reach this component unchanged. `pendingQuestions` names explicitly, by kind (Voz/Melodía/Ritmo), any real
// doubt question open on this exact quadrature - the same clarity "Dudas" already gives, now also here so picking
// a colour from "Corregir cues" is never an ambiguous guess about which doubt it resolves.
import { useContext, useEffect, useRef } from 'react'
import { colors, buttonSmall } from '../app/theme'
import ScrubbablePlayer, { type ScrubbablePlayerHandle } from './ScrubbablePlayer'
import { AudioExclusivityContext } from './audioExclusivity'
import { answerStatusLabel, KIND_LABEL, clipUrl, type QuestionKind, type VocalQuestion } from './vocalLogic'
import { COLOR_ES, bitsText, canPickBits, type PreviewQuadrature, type QuadratureInfo } from './editModeLogic'
import { formatMs } from './reviewLogic'

export default function QuadratureEditor({ quadrature, info, bits, positionLabel, colorHex, locked, onPick, onClose, inline = false, pendingQuestions = [] }: {
  quadrature: PreviewQuadrature
  info: QuadratureInfo
  /** The quadrature's bits right now, colours already picked (not applied) included. */
  bits: string
  /** "Compás 33 · pulso 1 → Compás 41 · pulso 1" on the Rekordbox grid. */
  positionLabel: string
  colorHex: (label: string | null) => string
  /** True while the global "Aplicar" is sending answers: picking is paused so nothing races it. */
  locked: boolean
  onPick: (bits: string) => void
  onClose: () => void
  /** Renders as a plain inline card under the waveform instead of a full-screen modal - "Corregir cues"'s edit
   * mode (2026-10-09); omitted/false keeps the original modal look for any other caller. */
  inline?: boolean
  /** Real open doubt questions on this exact quadrature, one per kind that has one - explicit, never ambiguous. */
  pendingQuestions?: { kind: QuestionKind; question: VocalQuestion }[]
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

  const changed = bits !== quadrature.stateBits
  const fixedBit = info.kinds[0] === null
  const pendingList = pendingQuestions.length > 0 && (
    <div style={{ fontSize: 11, color: colors.text, background: colors.accentWash, borderRadius: 6, padding: '6px 8px', lineHeight: 1.6 }}>
      {pendingQuestions.map(({ kind, question }) => (
        <div key={kind}><b>{KIND_LABEL[kind]}:</b> {answerStatusLabel(question)}</div>
      ))}
    </div>
  )
  const body = (
    <div onClick={inline ? undefined : (e) => e.stopPropagation()} style={{ background: colors.card, border: `1px solid ${colors.inputBorder}`, borderRadius: 10, padding: inline ? 14 : 18, width: inline ? undefined : 'min(520px, 92vw)', display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 14 }}>Cuadratura {quadrature.quadrature}</div>
          <div style={{ fontSize: 11, color: colors.textFaint }}>{positionLabel} <span>({formatMs(quadrature.startMs)} – {formatMs(quadrature.endMs)})</span></div>
        </div>
        {pendingList}

        <div>
          <ScrubbablePlayer
            ref={playerRef}
            src={clipUrl({ contentId: info.contentId, quadrature: quadrature.quadrature }, 0)}
            duration={Math.max(0, (quadrature.analyzerEndMs - quadrature.analyzerStartMs) / 1000)}
            onPlayingChange={(playing) => { if (playing) exclusivity?.notifyPlaying(id) }}
          />
          <div style={{ fontSize: 10.5, color: colors.textFaint, marginTop: 4 }}>Solo esta cuadratura, tal como la midió el análisis.</div>
        </div>

        <div>
          <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 6 }}>¿De qué color es?</div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 6 }}>
            {info.palette.map((p) => {
              const allowed = canPickBits(quadrature, info, p.bits)
              const picked = p.bits === bits
              return (
                <button
                  key={p.bits}
                  data-pick-bits={p.bits}
                  aria-pressed={picked}
                  disabled={locked || !allowed}
                  title={allowed ? undefined : 'Este tema no tiene melodía calculada: la armonía no se puede cambiar a mano, solo la voz y el ritmo.'}
                  onClick={() => onPick(p.bits)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 8, textAlign: 'left', padding: '7px 9px', borderRadius: 8, fontFamily: 'inherit', fontSize: 11.5,
                    cursor: locked || !allowed ? 'default' : 'pointer', opacity: allowed ? 1 : 0.35, color: colors.text,
                    background: picked ? colors.raised : 'transparent', border: `${picked ? 2 : 1}px solid ${picked ? colors.accent : colors.inputBorder}`,
                  }}
                >
                  <span style={{ width: 16, height: 16, borderRadius: 4, flex: 'none', background: colorHex(p.colorLabel) }} />
                  <span>
                    <b>{COLOR_ES[p.colorLabel] ?? p.colorLabel}</b>
                    <span style={{ display: 'block', color: colors.textDim, fontSize: 10.5 }}>{bitsText(p.bits, info.scheme)}</span>
                  </span>
                </button>
              )
            })}
          </div>
          {fixedBit && <div style={{ fontSize: 10.5, color: colors.textFaint, marginTop: 6 }}>Este tema no tiene melodía calculada: acá solo se pueden cambiar la voz y el ritmo.</div>}
        </div>

        <div style={{ fontSize: 11.5, color: changed ? colors.text : colors.textFaint, lineHeight: 1.5 }}>
          {changed
            ? <>Marcado como borrador: <b>{bitsText(bits, info.scheme)}</b> (el análisis dice {bitsText(quadrature.stateBits, info.scheme).toLowerCase()}). No se aplica hasta que toques «Aplicar respuestas», arriba.</>
            : 'Sin cambios: es el color que ya tiene.'}
        </div>
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          {changed && <button style={buttonSmall} disabled={locked} onClick={() => onPick(quadrature.stateBits)}>Volver al color del análisis</button>}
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
