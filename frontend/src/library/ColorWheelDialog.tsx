// «Qué significa cada color»: the six arcs on a wheel (the circle of fifths, majors outside and their relative minors
// inside), then what is not a key (Neutro, Voz) and the pads. It says what each colour is, never which one goes with
// which: that table belongs to game 6 alone. The names and keys are ARCS (tied to Python by a test), the pads come with
// the view.
import { useEffect, useState } from 'react'
import * as m from 'motion/react-m'
import { useReducedMotion } from 'motion/react'
import { X } from '../app/ui/icons'
import { colors, WHEEL_INK } from '../app/theme'
import { Button } from '../app/ui/Button'
import { Dialog } from '../app/ui/Dialog'
import { useTiming } from '../app/useTiming'
import { ARC_HALF, ARC_STEP, arcSector, polar } from '../mix-trainer/shared/arcSector'
import { ARCS, COLORS, type MixColor } from '../mix-trainer/shared/colorSystem'
import type { PlaylistView } from '../api/reviewSchemas'
import { T } from '../texts'

const SIZE = 360
const MID = SIZE / 2
const MAJOR = { outer: 170, inner: 118, text: 144 }
const MINOR = { outer: 114, inner: 76, text: 95 }
/** how long after the one before each sector comes in, in seconds */
const ONE_BY_ONE = 0.04

const toneOf = (name: string): string => COLORS.find((c) => c.name === name)!.hex

function Sector({ arc, index, dim, entered, onShow }: { arc: MixColor; index: number; dim: boolean; entered: boolean; onShow: (name: string | null) => void }) {
  const { base } = useTiming()
  const still = useReducedMotion()
  const centre = index * ARC_STEP
  // «F/C · Dm/Am»: two majors and their two minors, clockwise
  const [majors, minors] = (arc.keys ?? '').split(' · ').map((pair) => pair.split('/')) as [string[], string[]]
  const label = (text: string, side: number, radius: number, size: number, fill: string) => {
    const at = polar(MID, radius, centre + (side ? 1 : -1) * (ARC_HALF / 2))
    return <text key={text} x={at.x} y={at.y} textAnchor="middle" dominantBaseline="central" fontSize={size} fontWeight={800} fill={fill}>{text}</text>
  }
  return (
    <m.g data-arc={arc.name} data-dim={dim || undefined} tabIndex={0} role="img" aria-label={`${arc.title}: ${arc.keys}`}
      initial={still ? false : { opacity: 0 }} animate={{ opacity: dim ? 0.28 : 1 }} transition={{ ...base, delay: entered || still ? 0 : index * ONE_BY_ONE }}
      onMouseEnter={() => onShow(arc.name)} onMouseLeave={() => onShow(null)} onFocus={() => onShow(arc.name)} onBlur={() => onShow(null)}>
      {[0, 1].map((side) => (
        <path key={side} d={arcSector(MID, MAJOR.outer, MAJOR.inner, centre - (side ? 0 : ARC_HALF), centre + (side ? ARC_HALF : 0))} fill={arc.hex} stroke={WHEEL_INK} strokeOpacity={0.3} />
      ))}
      <path d={arcSector(MID, MINOR.outer, MINOR.inner, centre - ARC_HALF, centre + ARC_HALF)} fill={arc.hex} fillOpacity={0.26} />
      {majors.map((key, side) => label(key, side, MAJOR.text, 17, WHEEL_INK))}
      {minors.map((key, side) => label(key, side, MINOR.text, 13, colors.text))}
    </m.g>
  )
}

export default function ColorWheelDialog({ pads, onClose }: { pads: PlaylistView['pads']; onClose: () => void }) {
  const t = T.library.colorWheel
  const title = T.library.biblio.colores
  const [shown, setShown] = useState<string | null>(null)
  const [entered, setEntered] = useState(false)
  useEffect(() => {
    const timer = window.setTimeout(() => setEntered(true), 600)
    return () => window.clearTimeout(timer)
  }, [])
  const arc = ARCS.find((c) => c.name === shown)
  const [from, to] = (arc?.camelot ?? '').split('–')
  const plain: Array<[string, string, string]> = [
    ['GREEN', T.mixTrainer.colorSystem.neutro, t.neutroNota],
    ['PINK', T.mixTrainer.colorSystem.voz, t.vozNota],
  ]
  const heading = { fontSize: 12, fontWeight: 700, color: colors.textDim, marginBottom: 12 } as const
  return (
    <Dialog label={title} className="pha-dialog-wheel" onClose={onClose}>
      <div data-color-wheel>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12 }}>
          <h2 style={{ flex: 1, margin: 0, fontSize: 19 }}>{title}</h2>
          <Button kind="text" aria-label={T.library.biblio.cerrar} title={T.library.biblio.cerrar} onClick={onClose} style={{ width: 36, padding: 0 }}><X aria-hidden /></Button>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'center', gap: 40 }}>
          <div style={{ flex: 'none', width: SIZE, maxWidth: '100%', textAlign: 'center' }}>
            <div style={{ position: 'relative' }}>
              <svg viewBox={`0 0 ${SIZE} ${SIZE}`} width="100%" role="group" aria-label={t.rueda} style={{ display: 'block' }}>
                {ARCS.map((c, i) => <Sector key={c.name} arc={c} index={i} dim={!!shown && shown !== c.name} entered={entered} onShow={setShown} />)}
              </svg>
              <div data-wheel-centre aria-live="polite" style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 2, pointerEvents: 'none' }}>
                <b style={{ fontSize: 17 }}>{arc?.title ?? t.cadaColor}</b>
                <span style={{ fontSize: 12, color: colors.textDim, maxWidth: 130 }}>{arc?.keys ?? t.dosVecinas}</span>
                {arc && <span style={{ fontSize: 12, color: colors.textDim }}>{t.camelot(from ?? '', to ?? '')}</span>}
              </div>
            </div>
            <div style={{ fontSize: 12, color: colors.textDim, marginTop: 14 }}>{t.pie}</div>
          </div>
          <div style={{ flex: '1 1 340px', minWidth: 0 }}>
            <div style={heading}>{t.sinTonalidad}</div>
            {plain.map(([name, word, note]) => (
              <div key={name} data-plain-colour={name} style={{ display: 'flex', alignItems: 'center', gap: 14, marginBottom: 14 }}>
                <span aria-hidden style={{ flex: 'none', width: 36, height: 36, borderRadius: '50%', background: toneOf(name), boxShadow: `0 0 0 1px ${colors.dotEdge}` }} />
                <div><b style={{ fontSize: 14 }}>{word}</b><div style={{ fontSize: 13, color: colors.textDim }}>{note}</div></div>
              </div>
            ))}
            <div style={{ ...heading, marginTop: 22 }}>{t.pads}</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {pads.map((p) => (
                <div key={p.pad} data-pad={p.pad} style={{ flex: '1 0 62px', padding: '10px 2px', textAlign: 'center', borderRadius: 8, border: `1px solid ${colors.buttonBorder}` }}>
                  <b style={{ display: 'block', fontSize: 15 }}>{p.pad}</b>
                  <span style={{ fontSize: 11.5, color: colors.textDim, whiteSpace: 'nowrap' }}>{p.name}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </Dialog>
  )
}
