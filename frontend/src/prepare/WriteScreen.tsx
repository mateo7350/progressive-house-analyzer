// «Listos para escribir»: ONE list of what the button writes - cues, section hot cues and loop playlists. Everything on
// screen comes from the writer's own plan; the playlists are worked out with the MARKED tracks. The button waits for the
// backup box and for Rekordbox to be closed. Phases and ticks are what the writer reports, never a timer.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence } from 'motion/react'
import * as m from 'motion/react-m'
import { Check, ChevronLeft, MoreHorizontal } from 'lucide-react'
import { colors, transitionOf } from '../app/theme'
import { Button } from '../app/ui/Button'
import { Checkbox } from '../app/ui/Checkbox'
import { Menu } from '../app/ui/Menu'
import { Notice } from '../app/Notice'
import { T } from '../texts'
import type { LoopKey, LoopWriteReport, WriteTrack } from '../api/reviewSchemas'
import { writeLine } from '../library/loopPlaylistsLogic'
import { reviewApi } from './reviewApi'
import type { ReviewState } from './reviewState'
import type { ReviewEntry } from './reviewLogic'
import { UndoDialog, useLastWrite } from './UndoLastWrite'
import { Playlists, Strip, Tick, WriteRow } from './WriteRow'
import { arrivals, frozenIds, initialMarked, isWritable, onlyPlaylistRows, pendingRow, playlistLine, playlistsDue, segments, whenWords } from './writeScreenLogic'

const t = T.prepare.writeScreen
const POLL_MS = 150
const REKORDBOX_POLL_MS = 3000
/** A refused or rolled back playlist write: these are only ever raised before anything is committed. */
const PLAYLISTS_UNTOUCHED = new Set(['REKORDBOX_OPEN', 'REKORDBOX_OPEN_BEFORE_COMMIT', 'PLAYLISTS_CHANGED', 'FOLDER_NAME_TAKEN', 'FOLDER_GONE', 'PRE_COMMIT_CHECK_FAILED', 'BACKUP_HASH_MISMATCH', 'XML_BACKUP_HASH_MISMATCH'])

interface Props {
  /** The tracks ready to be written. */
  tracks: ReviewEntry[]
  /** Hardly anything written yet: the first write comes with one track marked. */
  /** nothing from the new-music folder has been written yet */
  nothingNewWritten: boolean
  review: ReviewState
  onBack: () => void
  onOpen: (key: string) => void
  onUndone: () => void
  /** «Ver qué me falta». */
  onMissing: () => void
  /** tracks PHA is still preparing: they appear here, unmarked, when done */
  preparing: number
}

type Run =
  | { at: 'idle' }
  | { at: 'writing'; count: number; keys: string[]; phase: 'copy' | 'write' | 'review' | null; verified: string[]; playlists: boolean }
  | { at: 'done'; written: number; keys: string[]; skipped: string[]; playlists: null | { ok: boolean; message: string } }
  | { at: 'failed'; message: string; unchanged: boolean }

type Loops = { of: string; report?: LoopWriteReport; failed?: string }

/** Follows the writer's steps until stopped; steps of an earlier write are ignored. */
async function followWrite(on: (phase: 'copy' | 'write' | 'review' | null, verified: string[]) => void): Promise<() => Promise<void>> {
  const before = await reviewApi.writeProgress()
  const earlier = before.ok ? before.data.run : -1
  const read = async (): Promise<void> => {
    const res = await reviewApi.writeProgress()
    if (res.ok && res.data.run !== earlier) on(res.data.phase, res.data.verified)
  }
  const timer = window.setInterval(() => void read(), POLL_MS)
  return async () => { window.clearInterval(timer); await read() }
}

function RekordboxState({ open }: { open: boolean }) {
  return (
    <span data-rekordbox-state style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: open ? colors.text : colors.textDim }}>
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" style={{ flex: 'none' }}>
        <circle cx="10" cy="10" r="9" fill={open ? colors.text : colors.rail} />
        <path d={open ? 'M10 5.5v5M10 14v.2' : 'M6 10.4l3 3 5.4-6'} fill="none" stroke={open ? colors.card : colors.text} strokeWidth="2" />
      </svg>
      {open ? t.rekordboxAbierto : t.rekordboxCerrado}
    </span>
  )
}

export default function WriteScreen({ tracks, preparing, nothingNewWritten, review, onBack, onOpen, onUndone, onMissing }: Props) {
  const [data, setData] = useState<WriteTrack[] | null>(null)
  /** the writer takes what was shown from this screen, with no read in between */
  const [oneRead, setOneRead] = useState(false)
  /** keys in the order they appeared here */
  const order = useRef<string[]>([])
  /** the list has been shown (even empty): what comes after is an arrival */
  const opened = useRef(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  /** What the person unmarked. null = not chosen yet: the default applies. */
  const [unmarked, setUnmarked] = useState<Set<string> | null>(null)
  const [firstTime, setFirstTime] = useState(false)
  const [loops, setLoops] = useState<Loops | null>(null)
  const [rekordboxOpen, setRekordboxOpen] = useState(review.rekordboxOpen)
  const [backupOk, setBackupOk] = useState(false)
  const [openRow, setOpenRow] = useState<string | null>(null)
  const [run, setRun] = useState<Run>({ at: 'idle' })
  const [reads, setReads] = useState(0)
  const [asking, setAsking] = useState(false)
  const [undone, setUndone] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const last = useLastWrite(reads)

  const ownCues = useCallback((key: string) => tracks.find((e) => e.key === key)?.manualCues ?? 0, [tracks])
  const notesOf = (x: WriteTrack): string[] => [...(tracks.find((e) => e.key === x.key)?.padNotes ?? []), ...(isWritable(x) || x.status === 'NOOP_ALREADY_CURRENT' ? [] : x.reasons)]

  // ---- what is on each track, today and after ----
  const keys = JSON.stringify(tracks.map((e) => [e.key, e.stateHash, e.wouldWrite]))
  const writing = run.at === 'writing'
  const latest = useRef({ tracks, ownCues, nothingNewWritten })
  latest.current = { tracks, ownCues, nothingNewWritten }
  useEffect(() => {
    if (writing) return
    let live = true
    const wanted = latest.current.tracks.map((e) => e.key)
    if (!wanted.length) {
      setData([]); setLoadError(null)
      if (review.loaded) { opened.current = true; setUnmarked((chosen) => chosen ?? new Set()) }
      return
    }
    void reviewApi.writeScreen(wanted).then((res) => {
      if (!live) return
      if (!res.ok) { setLoadError(res.message); return }
      setLoadError(null)
      const listedBefore = opened.current
      opened.current = true
      const arrived = arrivals(order.current, res.data.tracks.map((x) => x.key))
      setData(res.data.tracks)
      setOneRead(res.data.oneRead === true)
      setRekordboxOpen(res.data.rekordboxOpen)
      setUnmarked((chosen) => {
        if (chosen) return listedBefore && arrived.length ? new Set([...chosen, ...arrived]) : chosen  // arrives unmarked
        const fromNewMusic = (key: string) => latest.current.tracks.find((e) => e.key === key)?.source === 'new'
        const marked = initialMarked(res.data.tracks, latest.current.nothingNewWritten, fromNewMusic, latest.current.ownCues)
        setFirstTime(marked.size < res.data.tracks.filter(isWritable).length)
        return new Set(res.data.tracks.filter((x) => isWritable(x) && !marked.has(x.key)).map((x) => x.key))
      })
    })
    return () => { live = false }
  }, [keys, reads, writing])

  const written = run.at === 'done' ? run.keys : []
  const comparing = data === null && !loadError
  const rows = useMemo(() => {
    const listed = new Set(tracks.map((e) => e.key))
    // until Rekordbox has been read, the list is the saved plans
    const all = data ?? (loadError ? [] : tracks.map(pendingRow))
    const at = (key: string) => { const i = order.current.indexOf(key); return i < 0 ? order.current.length : i }
    return all.filter((x) => (writing || listed.has(x.key)) && !written.includes(x.key)).sort((a, b) => at(a.key) - at(b.key))
  }, [data, loadError, tracks, writing, written.join()]) // eslint-disable-line react-hooks/exhaustive-deps
  const marked = useMemo(() => new Set(rows.filter((x) => isWritable(x) && !unmarked?.has(x.key)).map((x) => x.key)), [rows, unmarked])

  // ---- the loop playlists, with the marked tracks ----
  const frozen = frozenIds(rows, marked)
  const listed = rows.map((x) => x.contentId)
  const loopsOf = JSON.stringify([frozen, listed, reads])
  // asked at the same time as the comparison, with the listed tracks: the button does not wait for one and then the other
  const nothingListed = data === null && listed.length === 0
  useEffect(() => {
    if (nothingListed || writing) return
    let live = true
    const [f, l] = JSON.parse(loopsOf) as [string[], string[]]
    void reviewApi.loopPlaylistsWrite(null, true, { frozen: f, listed: l }).then((r) => {
      if (live) setLoops(r.ok ? { of: loopsOf, report: r.data } : { of: loopsOf, failed: r.message })
    })
    return () => { live = false }
  }, [loopsOf, nothingListed, writing]) // eslint-disable-line react-hooks/exhaustive-deps
  const loopsNow = loops?.of === loopsOf ? loops : null
  // while writing, and after a write that failed, the playlists shown stay the ones that were on screen
  const keepShowing = writing || run.at === 'failed'
  const report = loopsNow?.report ?? (keepShowing ? loops?.report ?? null : null)
  const due = playlistsDue(report)
  const others = onlyPlaylistRows(report, new Set(listed))
  const nameOf = (l: LoopKey): string => report?.playlists.find((p) => p.loop === l)?.name ?? ''

  // Rekordbox opened or closed: noticed on its own (one question at a time: the server may be busy)
  useEffect(() => {
    if (writing) return
    let live = true
    let timer = 0
    const ask = async (): Promise<void> => {
      const r = await reviewApi.rekordboxOpen()
      if (!live) return
      if (r.ok) setRekordboxOpen(r.data.rekordboxOpen)
      timer = window.setTimeout(() => void ask(), REKORDBOX_POLL_MS)
    }
    timer = window.setTimeout(() => void ask(), REKORDBOX_POLL_MS)
    return () => { live = false; window.clearTimeout(timer) }
  }, [writing])

  const reread = (): void => { setReads((n) => n + 1); void review.refresh() }

  // ---- writing ----
  const write = async (): Promise<void> => {
    const chosen = rows.filter((x) => marked.has(x.key))
    const chosenKeys = chosen.map((x) => x.key)
    const shown = oneRead && chosen.every((x) => x.stateHash && x.shown)
      ? { hashes: Object.fromEntries(chosen.map((x) => [x.key, x.stateHash!])), cues: Object.fromEntries(chosen.map((x) => [x.key, x.shown!])) }
      : undefined
    const plan = due ? report : null
    const kept = frozen
    setBackupOk(false) // the next write asks again
    setOpenRow(null)
    setUndone(null)
    setFirstTime(false)
    setRun({ at: 'writing', count: chosen.length, keys: chosenKeys, phase: null, verified: [], playlists: false })
    let count = 0
    let skipped: string[] = []
    if (chosen.length) {
      const stop = await followWrite((phase, verified) => setRun((r) => (r.at === 'writing' ? { ...r, phase, verified } : r)))
      const res = await review.writeKeys(chosenKeys, shown)
      await stop()
      if (!res.ok) { setRun({ at: 'failed', message: res.message, unchanged: res.unchanged }); setReads((n) => n + 1); return }
      count = res.response.writtenCount
      const nameById = new Map(chosen.map((x) => [x.contentId, x.name]))
      skipped = Object.entries(res.response.results).filter(([, r]) => r.status !== 'WRITTEN')
        .map(([id, r]) => `${nameById.get(id) ?? id}: ${(r.reasons ?? []).join('; ') || r.status}`)
      if (count === 0) { setRun({ at: 'failed', message: [res.response.message, ...skipped].join(' '), unchanged: true }); setReads((n) => n + 1); return }
    }
    let playlists: null | { ok: boolean; message: string } = null
    if (plan) {
      setRun((r) => (r.at === 'writing' ? { ...r, playlists: true } : r))
      const res = await reviewApi.loopPlaylistsWrite(plan.lists, false, { frozen: kept })
      playlists = res.ok ? { ok: true, message: '' } : { ok: false, message: res.message }
      if (!res.ok && !chosen.length) { setRun({ at: 'failed', message: res.message, unchanged: PLAYLISTS_UNTOUCHED.has(res.error) }); setReads((n) => n + 1); return }
    }
    order.current = order.current.filter((k) => !chosenKeys.includes(k)) // one that comes back is an arrival
    setUnmarked(new Set())
    setRun({ at: 'done', written: count, keys: chosenKeys, skipped, playlists })
    setReads((n) => n + 1)
  }

  const undoDone = (ok: boolean, message: string): void => {
    setAsking(false)
    setUndone(message)
    if (!ok) return
    setRun({ at: 'idle' })
    setData(null) // what was read says «already written»: shown again only once Rekordbox has been looked at
    reread()
    onUndone()
  }

  const copyDetail = (message: string): void => {
    void navigator.clipboard.writeText(message).then(() => setCopied(true))
  }

  // while the track list is being read again (after a write or an undo it takes up to a minute) an empty screen is not
  // known to be empty: it says it is looking, never that there is nothing to write
  const rereading = review.loading && rows.length === 0 && others.length === 0 && run.at !== 'done'
  // with the saved plans already listed, the foot says what is going on; a line above would only move them
  const loading = !loadError && ((data === null && rows.length === 0) || rereading)
  const nothing = !loading && !loadError && rows.length === 0 && others.length === 0 && !due && !!loopsNow && !loopsNow.failed
  const canWrite = !comparing && backupOk && !rekordboxOpen && !review.writing && !review.cueBusy && !!loopsNow && (marked.size > 0 || due)
  const label = comparing ? t.botonComparando : marked.size > 0 ? t.botonEscribir(marked.size) : due ? t.actualizarPlaylists : t.elegiUno
  const handNotes = (report?.playlists ?? []).filter((p) => p.status === 'edited_by_hand' || p.status === 'deleted_by_hand')
  const writable = rows.filter(isWritable)

  const phase = run.at !== 'writing' ? null
    : run.playlists ? { text: t.fasePlaylists, done: '100%' }
      : run.phase === 'copy' ? { text: t.faseCopia, done: '33%' }
        : run.phase === 'write' ? { text: t.faseEscribe(run.count), done: '66%' }
          : run.phase === 'review' ? { text: t.faseRevisa, done: '100%' }
            : { text: run.count ? t.faseEmpezando : t.fasePlaylists, done: '4%' }

  return (
    <div data-write-screen style={{ display: 'flex', flexDirection: 'column', gap: 18, maxWidth: 1040, width: '100%', margin: '0 auto' }}>
      <header style={{ display: 'flex', alignItems: 'center', gap: '8px 18px', flexWrap: 'wrap' }}>
        <Button kind="text" data-back onClick={onBack} style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}><ChevronLeft size={16} aria-hidden />{T.prepare.preparar.titulo}</Button>
        <h1 style={{ margin: 0, flex: 1, fontSize: 24, fontWeight: 800, letterSpacing: '-0.01em' }}>{t.listosTitulo}</h1>
        {last && !writing && (
          <Menu data-write-more label={t.masOpciones} trigger={<MoreHorizontal size={18} aria-hidden />}
            items={[{ id: 'undo', label: t.deshacerUltima, detail: t.cuandoYCuantos(whenWords(last.writtenAt, new Date()), last.tracks.length), onSelect: () => { setUndone(null); setAsking(true) } }]} />
        )}
      </header>

      {undone && <div data-undo-write-result role="status" style={{ color: colors.textDim }}>{undone}</div>}

      {run.at === 'done' && (
        <m.section data-write-done role="status" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
          style={{ padding: '30px 28px', borderRadius: 14, border: `1px solid ${colors.cardBorder}`, background: colors.card, display: 'flex', flexWrap: 'wrap', gap: '20px 24px', alignItems: 'center' }}>
          <span aria-hidden="true" style={{ flex: 'none', display: 'grid', placeItems: 'center', width: 52, height: 52, borderRadius: '50%', background: colors.lime, color: colors.onLime }}><Check size={30} strokeWidth={3} /></span>
          <div style={{ flex: '1 1 320px' }}>
            <h2 data-write-result style={{ margin: 0, fontSize: 24, lineHeight: 1.25, fontWeight: 800 }}>{run.written ? t.escritos(run.written) : t.soloPlaylistsEscritas}</h2>
            <p style={{ margin: '4px 0 0', color: colors.textDim }}>{t.exportaUsb}</p>
            {run.playlists?.ok && run.written > 0 && <p data-loops-result style={{ margin: '4px 0 0', color: colors.textDim }}>{t.playlistsTambien}</p>}
            {run.playlists && !run.playlists.ok && <Notice kind="error" data-loops-result style={{ marginTop: 8 }}>{t.playlistsFallaron(run.playlists.message)}</Notice>}
            {run.skipped.length > 0 && <Notice kind="warn" data-write-skipped style={{ marginTop: 8 }}>{t.sinEscribir(run.skipped.length)}{run.skipped.map((s) => <span key={s} style={{ display: 'block' }}>{s}</span>)}</Notice>}
          </div>
          <div style={{ display: 'flex', gap: 10 }}>
            {last && run.written > 0 && <Button data-undo-write-open disabled={rekordboxOpen} onClick={() => { setUndone(null); setAsking(true) }}>{t.deshacer}</Button>}
            <Button kind="primary" data-write-back onClick={onBack}>{t.volverAPreparar}</Button>
          </div>
        </m.section>
      )}

      {loading && <div data-write-loading role="status" style={{ color: colors.textDim }}>{t.leyendo}</div>}
      {loadError && <Notice kind="error">{loadError}</Notice>}

      {nothing && run.at !== 'done' && (
        <section data-write-empty style={{ border: `1px dashed ${colors.buttonBorder}`, borderRadius: 14, padding: '56px 28px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14, textAlign: 'center' }}>
          <h2 style={{ margin: 0, fontSize: 20, fontWeight: 800 }}>{t.vacio}</h2>
          <Button data-write-missing onClick={onMissing}>{t.verQueFalta}</Button>
        </section>
      )}

      {rows.length === 0 && others.length === 0 && loopsNow?.failed && <Notice kind="warn" data-loops-failed>{t.playlistsNoSePudo(loopsNow.failed)}</Notice>}

      {firstTime && marked.size < writable.length && run.at === 'idle' && (
        <div data-write-first style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '8px 24px' }}>
          <p style={{ margin: 0, maxWidth: '62ch', color: colors.textDim }}>{t.primeraVez}</p>
          <Button data-write-all onClick={() => { setUnmarked(new Set()); setFirstTime(false) }}>{t.elegirTodos(writable.length)}</Button>
        </div>
      )}

      {(rows.length > 0 || others.length > 0 || (due && run.at !== 'done')) && (
        <section style={{ border: `1px solid ${colors.cardBorder}`, borderRadius: 14, background: colors.card, overflow: 'hidden' }}>
          <ul data-write-list style={{ listStyle: 'none', margin: 0, padding: 0 }}>
            <AnimatePresence initial={false}>
              {rows.map((x) => (
                <WriteRow key={x.key} x={x} comparing={comparing} marked={marked.has(x.key)} open={openRow === x.key}
                  writing={run.at === 'writing' ? (run.verified.includes(x.contentId) ? 'verified' : 'waiting') : null}
                  ownCues={ownCues(x.key)} notes={notesOf(x)}
                  playlists={<Playlists line={report ? playlistLine(report, x.contentId) : null} pending={!loopsNow && !keepShowing} nameOf={nameOf} />}
                  onMark={(on) => setUnmarked((before) => { const next = new Set(before); if (on) next.delete(x.key); else next.add(x.key); return next })}
                  onToggle={() => setOpenRow((k) => (k === x.key ? null : x.key))}
                  onOpen={() => onOpen(x.key)} />
              ))}
              {others.map((o) => (
                <m.li key={o.contentId} data-write-other={o.contentId} exit={{ height: 0, opacity: 0 }} style={{ overflow: 'hidden', borderBottom: `1px solid ${colors.divider}`, padding: '14px 18px 15px 56px', display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <span style={{ display: 'flex', gap: 14, alignItems: 'baseline' }}>
                    <span style={{ flex: 1, minWidth: 0, fontSize: 15, fontWeight: 700 }}>{o.name}</span>
                    <span style={{ flex: 'none', fontSize: 14, color: colors.textFaint }}>{t.soloPlaylist}</span>
                  </span>
                  <span style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px 24px' }}>
                    <Strip pieces={segments(o.strip, o.durationMs)} />
                    {report && <Playlists line={playlistLine(report, o.contentId)} pending={false} nameOf={nameOf} />}
                    {writing && run.at === 'writing' && run.verified.length > 0 && run.playlists && <Tick />}
                  </span>
                </m.li>
              ))}
            </AnimatePresence>
          </ul>

          <footer style={{ minHeight: 96, padding: 18, background: colors.raised, display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '14px 28px' }}>
            {phase ? (
              <div data-writing role="status" style={{ flex: '1 1 100%', display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 16 }}>
                  <span style={{ fontWeight: 700 }}>{phase.text}</span>
                  <span style={{ color: colors.textFaint }}>{t.noAbras}</span>
                </div>
                <div role="progressbar" aria-label={t.avance} style={{ height: 6, borderRadius: 3, background: colors.rail, overflow: 'hidden' }}>
                  <div style={{ width: phase.done, height: '100%', background: colors.limeEdge, transition: transitionOf('width') }} />
                </div>
              </div>
            ) : run.at === 'failed' ? (
              <>
                <div data-write-failed role="alert" style={{ flex: '1 1 380px' }}>
                  <Notice kind="error" style={{ fontSize: 17, fontWeight: 800 }}>{run.unchanged ? t.noSeEscribioNada : t.noTerminoBien}</Notice>
                  <div style={{ marginTop: 3, color: colors.textDim }}>{run.message}</div>
                </div>
                <div style={{ display: 'flex', gap: 10 }}>
                  <Button onClick={() => copyDetail(run.message)}>{copied ? T.prepare.preparar.copiado : T.prepare.preparar.copiarDetalle}</Button>
                  <Button kind="primary" data-write-retry onClick={() => { setCopied(false); setRun({ at: 'idle' }); reread() }}>{t.probarOtraVez}</Button>
                </div>
              </>
            ) : (
              <>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {comparing
                    ? <span data-write-comparing role="status" style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: colors.textDim }}><span aria-hidden="true" style={{ flex: 'none', width: 20, height: 20, borderRadius: '50%', background: colors.rail }} />{t.comparando}</span>
                    : <RekordboxState open={rekordboxOpen} />}
                  <label style={{ display: 'flex', alignItems: 'center', gap: 10, minHeight: 32, fontSize: 14, fontWeight: 600, cursor: 'pointer' }}>
                    <Checkbox data-write-backup checked={backupOk} onChange={(e) => setBackupOk(e.target.checked)} />
                    {t.hiceElBackup}
                  </label>
                  {report?.folder === 'create' && due && <span style={{ fontSize: 13, color: colors.textDim }}>{T.library.loopPlaylistsPanel.carpetaNueva}</span>}
                  {handNotes.map((p) => <span key={String(p.loop)} style={{ fontSize: 13, color: colors.textDim }}>{writeLine(p)}</span>)}
                  {loopsNow?.failed && <Notice kind="warn" data-loops-failed style={{ fontSize: 13 }}>{t.playlistsNoSePudo(loopsNow.failed)}</Notice>}
                </div>
                <Button kind="primary" data-write-confirm disabled={!canWrite} style={{ minHeight: 56, minWidth: 260, fontSize: 17, padding: '0 26px' }} onClick={() => void write()}>{label}</Button>
              </>
            )}
          </footer>
        </section>
      )}

      {preparing > 0 && run.at === 'idle' && <p data-write-preparing style={{ margin: 0, fontSize: 14, color: colors.textFaint }}>{t.preparandoMas(preparing)}</p>}

      <AnimatePresence>{asking && last && <UndoDialog key="undo" last={last} rekordboxOpen={rekordboxOpen} onClose={() => setAsking(false)} onDone={undoDone} />}</AnimatePresence>
    </div>
  )
}
