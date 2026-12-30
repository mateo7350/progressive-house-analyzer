// The column between the two players: the five steps, what to mark now, the corrections, the fragment ends and, in the
// last step, the same loops and matches as on the waveforms, as two lists that also work with the keyboard.
import type { ReactNode } from 'react'
import { Button } from '../../../app/ui/Button'
import { Check, Repeat, X } from '../../../app/ui/icons'
import { T } from '../../../texts'
import { bloques, type Bloque, type Ronda } from './encastre'
import { toneHex } from './fitLibrary'
import { allBlocks, fragmentCount, marks, matchNumbers, ready, STEPS, type FragKey, type Play, type Union } from './fitPlay'
import { cualDe, fragmentName, type Correction } from './fitTell'

const t = T.mixTrainer.fitFragments

interface PanelActions {
  onConfirm: () => void
  onBack: () => void
  onEvaluate: () => void
  onCorrection: (c: Correction) => void
  onEnd: (k: FragKey, id: number, end: 'de' | 'a') => void
  onRemove: (k: FragKey, id: number) => void
  onPick: (id: string, byKeyboard: boolean) => void
  onUnmatch: (union: Union) => void
}

interface Props extends PanelActions { round: Ronda; play: Play; fixes: Correction[] }

interface Said { title: string; explain: string; data?: [string, string][]; button: string }

/** The words of each step, before and after it is confirmed. */
function said({ round, play }: Props): Said {
  const mark = (done: boolean) => (done ? t.marcado : t.falta)
  if (play.step === 'pivot') {
    const q = play.piv
    if (!q) return { title: t.marcaPivots, explain: t.marcaPivotsExp, data: [[t.pivotDe('A'), mark(play.pa !== null)], [t.pivotDe('B'), mark(play.pb !== null)]], button: t.confirmarPivots }
    return { title: t.pivotsTitulo[q.ok]!, explain: q.ok < 2 ? t.sigueConPivots : t.paraSeJuntan(round.que), button: t.seguir }
  }
  if (play.step === 'play') {
    const q = play.played
    if (!q) return { title: t.marcaPlay, explain: t.marcaPlayExp, data: [[t.playEnA, mark(play.p !== null)]], button: t.confirmarPlay }
    return { title: q.ok ? t.playBien : t.playMal, explain: q.ok ? t.faltaCierre : t.sigueConPlay, button: t.seguir }
  }
  if (play.step === 'close') {
    const q = play.closed
    if (!q) return { title: t.marcaCierre, explain: t.marcaCierreExp, data: [[t.cierreEnB, mark(play.c !== null && play.c > (play.pb ?? 0))]], button: t.confirmarCierre }
    return { title: q.ok ? t.cierreBien : t.cierreMal, explain: q.ok ? t.faltanFragmentos : t.sigueConCierre, button: t.seguir }
  }
  const count = fragmentCount(play)
  if (!count) return { title: t.marcaFragmentos, explain: t.marcaFragmentosExp, button: t.revisar }
  const [right, total, extra] = count
  return { title: right === total && !extra ? t.todosBien : t.marcasteBien(right, total, extra), explain: t.sigueConFragmentos, button: t.seguir }
}

/** Each fragment's two ends, for one track: choosing one moves it, the cross takes the fragment away. */
function Ends({ play, k, onEnd, onRemove }: { play: Play; k: FragKey; onEnd: PanelActions['onEnd']; onRemove: PanelActions['onRemove'] }) {
  const list = play[k]
  const cual = cualDe(k === 'ma')
  const open = list.findIndex((y) => y.a === null)
  const edit = play.edit?.k === k ? play.edit : null
  const next = edit ? t.moveEl(edit.end, list.findIndex((y) => y.id === edit.id) + 1) : open >= 0 ? t.marcaElFinal(open + 1) : list.length ? t.siHayOtro : t.marcaElInicio
  return (
    <div data-ends={cual}>
      <b>{t.trackDe(cual)}</b>
      {list.map((y, i) => (
        <div className="fit-ff" key={y.id}>
          <b>{i + 1}</b>
          {(['de', 'a'] as const).map((end) => (
            <button type="button" className="pha-fit-end" key={end} aria-pressed={edit?.id === y.id && edit.end === end} disabled={y[end] === null} onClick={() => onEnd(k, y.id, end)}>
              {end === 'de' ? t.inicio : t.final}
            </button>
          ))}
          <button type="button" className="pha-fit-x" aria-label={t.sacarFragmento(i + 1, cual)} onClick={() => onRemove(k, y.id)}><X aria-hidden /></button>
        </div>
      ))}
      <p className="pha-game-hint">{next}</p>
    </div>
  )
}

function Block({ round, play, block, number, onPick }: { round: Ronda; play: Play; block: Bloque; number: number; onPick: PanelActions['onPick'] }) {
  const name = fragmentName(round, block.esA, block)
  const loop = play.loops[block.id] ?? 0
  const on = block.id === play.menu || block.id === play.sel
  return (
    <button type="button" className="pha-fit-block" data-block={block.id} data-matched={number || undefined} aria-pressed={on} aria-label={t.fragmentoAria(t.nombreDeTrack(name, cualDe(block.esA)), loop, number)} onClick={(e) => onPick(block.id, e.detail === 0)}>
      <u style={{ background: toneHex((block.esA ? round.A : round.B).col[block.de]) }} />
      <span>{name}</span>
      {loop > 0 && <b><Repeat aria-hidden />{loop}</b>}
      {number > 0 && <em>{number}</em>}
    </button>
  )
}

/** The mix: both lists, cut at the pivot, what comes next and the matches made. */
function Mix({ round, play, onPick, onUnmatch }: Pick<Props, 'round' | 'play' | 'onPick' | 'onUnmatch'>) {
  const number = matchNumbers(play.une)
  const blocks = allBlocks(round, play)
  const find = (id: string) => blocks.find((b) => b.id === id)
  const name = (b: Bloque) => fragmentName(round, b.esA, b)
  const column = (esA: boolean, post: boolean) => (
    <div>
      {bloques(round, marks(play), esA).filter((b) => b.post === post).map((b) => <Block key={b.id} round={round} play={play} block={b} number={number(b.id)} onPick={onPick} />)}
    </div>
  )
  const chosen = find(play.sel)
  const open = find(play.menu)
  const waiting = chosen && !play.une.some((u) => u.a === chosen.id)
  const guide: string = play.notice ? (play.notice === 'a' ? t.aYaPaso : t.bDespuesDelCierre)
    : open?.esA ? t.elegiLoopA(name(open))
      : open && chosen ? t.vaCon(name(chosen), name(open))
        : open ? t.elegiLoopB(name(open))
          : waiting ? t.tocaEnB(name(chosen))
            : play.une.length ? t.seguiConOtro : t.tocaEnA
  return (
    <>
      <div className="fit-columns">
        <b>{t.trackA}</b>
        <b>{t.trackB}</b>
      </div>
      <div className="fit-columns pre">{column(true, false)}{column(false, false)}</div>
      <div className="fit-pivot"><span>{t.pivot}</span></div>
      <div className="fit-columns">{column(true, true)}{column(false, true)}</div>
      <p className="fit-guide" aria-live="polite">{guide}</p>
      {play.une.length > 0 && (
        <div className="fit-matches">
          {play.une.map((u) => {
            const a = find(u.a)
            const b = find(u.b)
            return a && b && (
              <button type="button" className="pha-fit-match" key={`${u.a}-${u.b}`} aria-label={t.sacarMatch(name(a), name(b))} onClick={() => onUnmatch(u)}>
                <em>{number(u.a)}</em>
                <span>{t.con(name(a), name(b))}</span>
                <X aria-hidden />
              </button>
            )
          })}
        </div>
      )}
    </>
  )
}

export default function FitPanel(props: Props) {
  const { play, fixes } = props
  const step = STEPS.indexOf(play.step)
  const mixing = play.step === 'mezcla'
  const words = mixing ? null : said(props)
  let body: ReactNode
  if (!words) body = <Mix round={props.round} play={play} onPick={props.onPick} onUnmatch={props.onUnmatch} />
  else {
    body = (
      <>
        <h2>{words.title}</h2>
        <p className="fit-explain">{words.explain}</p>
        {words.data && (
          <dl className="fit-data">
            {words.data.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
          </dl>
        )}
        {play.step === 'frag' && !play.read && (
          <div className="fit-columns ends">
            <Ends play={play} k="ma" onEnd={props.onEnd} onRemove={props.onRemove} />
            <Ends play={play} k="mb" onEnd={props.onEnd} onRemove={props.onRemove} />
          </div>
        )}
        {fixes.length > 0 && (
          <div className="fit-fixes">
            {fixes.map((c) => (
              <button type="button" className="pha-fit-fix" key={c.id} data-fix={c.id} aria-pressed={play.cor === c.id} onClick={() => props.onCorrection(c)}>
                <em style={{ background: c.color }}>{c.ok ? <Check aria-hidden /> : c.n}</em>
                <span>
                  <b>{c.title}</b>
                  <small>{c.text}</small>
                </span>
              </button>
            ))}
          </div>
        )}
      </>
    )
  }
  return (
    <section className="fit-panel" aria-label={t.loQueMarcas}>
      <ol className="fit-steps">
        {t.pasos.map((name, i) => <li key={name} data-state={i === step ? 'here' : i < step ? 'done' : undefined} aria-current={i === step ? 'step' : undefined}>{name}</li>)}
      </ol>
      {body}
      <div className="fit-buttons">
        {mixing && <Button onClick={props.onBack}>{t.volver}</Button>}
        {words
          ? <Button kind="primary" data-confirm disabled={!ready(play)} onClick={props.onConfirm}>{words.button}</Button>
          : <Button kind="primary" data-confirm onClick={props.onEvaluate}>{t.evaluar}</Button>}
      </div>
    </section>
  )
}
