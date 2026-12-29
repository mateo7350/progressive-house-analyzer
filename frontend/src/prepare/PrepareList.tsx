// Preparar's first screen: what the person still has to do, what is ready to write and what is done, counted in tracks. Each row
// says what is missing and has ONE button. System errors are one line apart. While anything is loading it says so - never "0".
import { useEffect, useState, type ReactNode } from 'react'
import { AnimatePresence, useIsPresent } from 'motion/react'
import * as m from 'motion/react-m'
import { ChevronRight, CircleAlert, RefreshCw, Trash2, TriangleAlert } from '../app/ui/icons'
import { colors } from '../app/theme'
import { useTiming } from '../app/useTiming'
import UnanalyzedTracksSection from './UnanalyzedTracksSection'
import RemoveTrackDialog from './RemoveTrackDialog'
import { ALL_GROUP, groupLabel } from './playlistLogic'
import type { LibraryScanResult } from './newLibraryScan'
import { splitArtistTitle, type PlaylistGroup, type ReviewEntry } from './reviewLogic'
import { actionText, missingText, withDeparted, type Progress } from './steps'
import { faint, Segments } from './ui'
import { Button } from '../app/ui/Button'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Select } from '../app/ui/Select'
import { Checkbox } from '../app/ui/Checkbox'

export type ListTab = 'falta' | 'completos'

export interface Row {
  entry: ReviewEntry
  progress: Progress
}

interface Props {
  loading: boolean
  loadError: string | null
  tab: ListTab
  onTab: (tab: ListTab) => void
  falta: Row[]
  completos: Row[]
  /** «Pendientes» as it was when the list was last on screen, and the tracks that are finished now */
  before: Row[]
  finished: ReadonlySet<string>
  errors: Row[]
  readyCount: number
  preparingCount: number
  /** the plans being calculated: what each row is waiting for, and the whole batch */
  calculation: { running: string[]; queued: string[]; batch: { done: number; total: number; secondsLeft: number | null } | null }
  onOpen: (key: string) => void
  onReady: () => void
  query: string
  onQuery: (q: string) => void
  groups: PlaylistGroup[]
  playlist: string
  onPlaylist: (id: string) => void
  onRefresh: () => void
  refreshing: boolean
  onRemoved: (keys: string[]) => void
  scan: Pick<LibraryScanResult, 'configured' | 'libraryPath' | 'filesFound' | 'invalid'> | null
  scanError: string | null
  newCount: number
}

/** One track of a list. A finished one closes and the ones below move up; on its way out it is only a picture. */
function ListRow({ row, children }: { row: Row; children: ReactNode }) {
  const here = useIsPresent()
  const { after } = useTiming()
  return (
    <m.li data-row={here ? row.entry.key : undefined} data-step-kind={row.progress.step} aria-hidden={here ? undefined : true} exit={{ height: 0, opacity: 0, transition: after }}
      style={{ borderTop: `1px solid ${colors.divider}`, marginTop: -1, overflow: 'hidden', pointerEvents: here ? undefined : 'none' }}>
      <div style={{ padding: '14px 18px', display: 'flex', gap: '10px 20px', alignItems: 'center', flexWrap: 'wrap' }}>{children}</div>
    </m.li>
  )
}

export default function PrepareList(p: Props) {
  const t = T.prepare.preparar
  const [unanalyzed, setUnanalyzed] = useState(false)
  const [selecting, setSelecting] = useState(false)
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set())
  const [removing, setRemoving] = useState(false)
  const [showErrors, setShowErrors] = useState(false)
  const [copied, setCopied] = useState(false)
  // the first picture still has the rows that have just finished; the next one does not, and they are seen leaving
  const [first, setFirst] = useState(() => !p.loading && withDeparted(p.before, p.falta, (r) => r.entry.key, p.finished).length > p.falta.length)
  const [closing, setClosing] = useState(first)
  useEffect(() => { setFirst(false) }, [])
  const rows = p.tab !== 'falta' ? p.completos : first ? withDeparted(p.before, p.falta, (r) => r.entry.key, p.finished) : p.falta

  const errorWhy = (e: ReviewEntry) => (e.audioMissing ? t.faltaElAudio(e.path) : e.flags.find((f) => f.severity === 'blocker')?.reason_es ?? t.fallaAlCalcular)
  const copy = () => {
    void navigator.clipboard.writeText(p.errors.map((r) => `${r.entry.name}: ${errorWhy(r.entry)}`).join('\n')).then(() => setCopied(true))
  }
  const toggle = (key: string) => setChosen((s) => { const next = new Set(s); if (next.has(key)) next.delete(key); else next.add(key); return next })
  const allRows = [...p.falta, ...p.completos, ...p.errors]

  const count = (id: 'falta' | 'listos' | 'completos', label: string, n: number, onClick: () => void) => {
    const on = p.tab === id
    return (
      <button type="button" data-count={id} aria-pressed={id === 'listos' ? undefined : on} onClick={onClick} disabled={p.loading}
        style={{ flex: '1 1 190px', textAlign: 'left', padding: '14px 18px', borderRadius: 12, border: `1px solid ${on ? colors.text : colors.cardBorder}`, background: on ? colors.selected : colors.card, color: colors.text, fontFamily: 'inherit', cursor: p.loading ? 'default' : 'pointer' }}>
        <div style={{ fontSize: 14, fontWeight: 700 }}>{label}</div>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
          <span data-count-value style={{ fontSize: 28, fontWeight: 800 }}>{p.loading ? '…' : n}</span>
          <span style={faint}>{t.tracks(n)}</span>
        </div>
      </button>
    )
  }

  // only a row whose plan is missing or out of date is waiting for a calculation
  const waitingWord = (e: ReviewEntry) => {
    if (!e.contentId || !(e.planMissing || e.status === 'desactualizado')) return null
    return p.calculation.running.includes(e.contentId) ? t.calculandoAhora : p.calculation.queued.includes(e.contentId) ? t.esperaSuTurno : null
  }
  const batch = p.calculation.batch && p.calculation.batch.total > 1 && p.falta.some((r) => waitingWord(r.entry)) ? p.calculation.batch : null

  const row = (r: Row, action: ReactNode) => {
    const { entry, progress } = r
    const name = splitArtistTitle(entry.name)
    return (
      <ListRow key={entry.key} row={r}>
        {selecting && <Checkbox data-row-check aria-label={entry.name} checked={chosen.has(entry.key)} onChange={() => toggle(entry.key)} />}
        <div style={{ flex: 1, minWidth: 260 }}>
          <div style={{ fontSize: 14, fontWeight: 700 }}>{name.title} <span style={{ ...faint, fontWeight: 400 }}>{name.artist}</span></div>
          {progress.group === 'error' ? <div style={faint}>{errorWhy(entry)}</div> : <div data-row-missing style={faint}>{missingText(progress)}</div>}
        </div>
        {waitingWord(entry) && <span data-row-calculation style={faint}>{waitingWord(entry)}</span>}
        <Segments progress={progress} />
        {action}
      </ListRow>
    )
  }
  const open = (r: Row) => (
    <Button data-row-action style={{ flex: '0 0 216px', justifyContent: 'space-between', minHeight: 40 }} onClick={() => p.onOpen(r.entry.key)}>
      {actionText(r.progress)}<span style={{ display: 'flex', color: colors.textFaint }}><ChevronRight /></span>
    </Button>
  )
  const table = (list: Row[], name: string) => (
    <ul key={`${name}|${p.query}|${p.playlist}`} style={{ listStyle: 'none', margin: 0, padding: 0, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, background: colors.card, overflow: 'hidden' }}>
      <AnimatePresence initial={false} onExitComplete={() => setClosing(false)}>{list.map((r) => row(r, open(r)))}</AnimatePresence>
    </ul>
  )

  return (
    <div data-prepare-list style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
        {count('falta', t.pendientes, p.falta.length, () => p.onTab('falta'))}
        {count('listos', t.listosParaEscribir, p.readyCount, p.onReady)}
        {count('completos', t.completos, p.completos.length, () => p.onTab('completos'))}
      </div>

      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <input data-search value={p.query} onChange={(e) => p.onQuery(e.target.value)} placeholder={t.buscar} aria-label={t.buscar}
          style={{ flex: '1 1 220px', minHeight: 36, padding: '0 12px', borderRadius: 8, border: `1px solid ${colors.buttonBorder}`, background: colors.card, color: colors.text, fontFamily: 'inherit', fontSize: 13, boxSizing: 'border-box' }} />
        {p.groups.length > 0 && (
          <Select data-playlist value={p.playlist} onChange={(e) => p.onPlaylist(e.target.value)} aria-label={t.todasLasPlaylists}
            style={{ minHeight: 36, padding: '0 10px', borderRadius: 8, border: `1px solid ${colors.buttonBorder}`, background: colors.card, color: colors.text, fontFamily: 'inherit', fontSize: 13, maxWidth: 260 }}>
            <option value={ALL_GROUP}>{t.todasLasPlaylists}</option>
            {p.groups.map((g) => <option key={g.id} value={g.id}>{groupLabel(g)}</option>)}
          </Select>
        )}
        <Button data-refresh onClick={p.onRefresh} disabled={p.refreshing}><RefreshCw />{p.refreshing ? t.actualizando : t.actualizar}</Button>
        <Button data-select-mode onClick={() => { setSelecting((v) => !v); setChosen(new Set()) }}>{selecting ? t.cancelar : t.sacarTracks}</Button>
        {selecting && chosen.size > 0 && <Button data-remove-chosen onClick={() => setRemoving(true)}><Trash2 aria-hidden />{t.sacarSeleccionados(chosen.size)}</Button>}
      </div>

      {p.loadError && <Notice kind="error" role="alert" data-load-error style={{ fontSize: 13, background: colors.selected, borderRadius: 8, padding: '8px 12px' }}>{p.loadError}</Notice>}

      {p.loading ? (
        <div data-loading role="status" style={{ ...faint, padding: '24px 4px' }}>{p.loadError ? null : t.cargando}</div>
      ) : (
        <>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '12px 24px' }}>
            <div style={{ flex: '1 1 320px' }}>
              {batch && (
                <div data-batch role="status" style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: 14, color: colors.textDim }}>
                  <div style={{ display: 'flex', gap: 12, justifyContent: 'space-between', flexWrap: 'wrap' }}>
                    <span>{t.calculandoLaTanda(batch.secondsLeft === null ? null : Math.max(1, Math.round(batch.secondsLeft / 60)))}</span>
                    <span data-batch-count style={{ fontWeight: 800, color: colors.text }}>{t.posicionDe(String(batch.done), String(batch.total))}</span>
                  </div>
                  <progress aria-label={t.avance} value={batch.done} max={batch.total} style={{ width: '100%', height: 6, accentColor: colors.limeEdge }} />
                </div>
              )}
              {!batch && p.preparingCount > 0 && (
                <div data-preparing-line role="status" style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: colors.textDim }}>
                  <span aria-hidden="true" style={{ flex: 'none', width: 8, height: 8, borderRadius: '50%', background: colors.text }} />
                  {t.preparandoMas(p.preparingCount)}
                </div>
              )}
            </div>
            {p.tab === 'falta' && p.falta.length > 0 && <Button kind="primary" data-start-first style={{ minHeight: 44, padding: '0 20px' }} onClick={() => p.onOpen(p.falta[0]!.entry.key)}>{t.empezarPorElPrimero}</Button>}
          </div>
          {rows.length === 0 && !(closing && p.tab === 'falta') ? (
            <div data-empty style={{ ...faint, padding: '18px 4px' }}>{p.query || p.playlist !== ALL_GROUP ? t.nadaCoincide : p.tab === 'falta' ? t.sinPendientes : t.nadaCompleto}</div>
          ) : (
            table(rows, p.tab)
          )}
        </>
      )}

      {!p.loading && p.errors.length > 0 && (
        <div data-errors style={{ borderTop: `1px solid ${colors.cardBorder}`, paddingTop: 10 }}>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 13 }}>
            <CircleAlert aria-hidden />
            <span>{t.conError(p.errors.length)}</span>
            <Button data-copy-errors onClick={copy}>{copied ? t.copiado : t.copiarDetalle}</Button>
            <Button data-show-errors aria-expanded={showErrors} onClick={() => setShowErrors((v) => !v)}>{showErrors ? t.cerrar : T.prepare.pasos.ver}</Button>
          </div>
          {showErrors && <div style={{ marginTop: 10 }}>{table(p.errors, 'error')}</div>}
        </div>
      )}

      <div style={{ borderTop: `1px solid ${colors.cardBorder}`, paddingTop: 10, display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'flex-start' }}>
        <Button data-unanalyzed aria-expanded={unanalyzed} onClick={() => setUnanalyzed((v) => !v)}>{t.sinAnalizar}</Button>
        {p.scanError && <Notice kind="error" style={{ fontSize: 12 }}>{p.scanError}</Notice>}
        {unanalyzed && (
          <div style={{ alignSelf: 'stretch', border: `1px solid ${colors.cardBorder}`, borderRadius: 12, padding: 16 }}>
            {p.scan?.configured && (
              <div style={{ ...faint, marginBottom: 10 }}>
                {p.scan.libraryPath} · {p.newCount} {T.common.elegir.temaTemas(p.newCount === 1)} · {p.scan.filesFound} {p.scan.filesFound === 1 ? T.prepare.prepareView.archivoRevisado : T.prepare.prepareView.archivosRevisados}
                {p.scan.invalid.length > 0 && T.prepare.prepareView.conProblemas(p.scan.invalid.length)}
              </div>
            )}
            {p.scan && !p.scan.configured && <Notice kind="warn" style={{ fontSize: 12, marginBottom: 10 }}>{T.prepare.prepareView.faltaElegirLaCarpetaDe}</Notice>}
            <UnanalyzedTracksSection />
            {(p.scan?.invalid ?? []).map((e) => <div key={e.path} style={faint}><TriangleAlert style={{ verticalAlign: -3, marginRight: 6 }} />{e.reason.replace(/_/g, ' ')}: {e.path}</div>)}
          </div>
        )}
      </div>

      <AnimatePresence>{removing && (
        <RemoveTrackDialog key="remove"
          selection={allRows.filter((r) => chosen.has(r.entry.key)).map((r) => ({ id: r.entry.key, key: r.entry.key, path: r.entry.path, label: r.entry.name }))}
          onClose={() => { setRemoving(false); setSelecting(false); setChosen(new Set()) }}
          onDone={p.onRemoved} />
      )}</AnimatePresence>
    </div>
  )
}
