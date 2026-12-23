// "Listos para escribir": ONE button that writes the cues, the section hot cues and the loop playlists. The list on screen is
// the preview of exactly what the button writes, and the button waits for the backup box. While hardly anything has been written
// yet it offers stages: one track, about ten, the rest. The loop playlists use the same write as their own panel, after the cues, and only when every ready track is written.
import { useState } from 'react'
import { colors } from '../app/theme'
import { expectedLists, hasChanges } from '../library/loopPlaylistsLogic'
import { reviewApi } from './reviewApi'
import { UndoLastWrite } from './UndoLastWrite'
import type { LoopState } from './loopState'
import type { ReviewState } from './reviewState'
import { replacedCuesWarning, type ReviewEntry } from './reviewLogic'
import { Button, dim, faint, Headline } from './ui'
import { T } from '../texts'

interface Props {
  /** The tracks ready to be written. */
  tracks: ReviewEntry[]
  /** A first big load (hardly anything written yet): offer to write one, then about ten, then the rest. */
  staged: boolean
  review: ReviewState
  loops: LoopState
  onBack: () => void
  onOpen: (key: string) => void
  onUndone: () => void
}

function WriteResult({ result }: { result: NonNullable<ReviewState['lastWrite']> }) {
  const t = T.prepare.reviewSection
  const allOk = result.writtenCount > 0 && result.pendingCount === 0
  return (
    <div data-write-result role="status" style={{ padding: '10px 12px', borderRadius: 10, background: allOk ? colors.goodWash : colors.dangerWash, fontSize: 12, lineHeight: 1.6, color: colors.text }}>
      <div style={{ fontWeight: 700, color: allOk ? colors.good : colors.warn }}>{allOk ? t.escritoEnRekordbox : t.revisaElResultado}</div>
      <div>{t.escritosSinEscribir(result.writtenCount, result.pendingCount)}</div>
      <div>{result.message}</div>
      {Object.entries(result.results).filter(([, r]) => r.status !== 'WRITTEN').map(([id, r]) => (
        <div key={id} style={{ color: colors.textFaint }}>{id}: {r.status}{r.reasons && r.reasons.length ? ` - ${r.reasons.join('; ')}` : ''}</div>
      ))}
    </div>
  )
}

type Stage = 'uno' | 'diez' | 'todos'

export default function WriteScreen({ tracks, staged, review, loops, onBack, onOpen, onUndone }: Props) {
  const t = T.prepare.preparar
  const d = T.prepare.reviewSection
  const [backupOk, setBackupOk] = useState(false)
  const [stage, setStage] = useState<Stage>('uno')
  const [busy, setBusy] = useState(false)
  const [loopsSaid, setLoopsSaid] = useState<{ ok: boolean; text: string } | null>(null)
  const state = loops.state
  // the lists as shown: the write refuses if they are different by then, so nothing is written that was not on screen
  const loopsDue = !!state && state.outdated
  const loopNames = (contentId: string | null) => (state?.playlists ?? []).filter((p) => p.willBeCreated && p.entries.some((e) => e.contentId === contentId)).map((p) => p.name)

  // the first big load goes in stages: first ONE track (preferably one with cues of the person's own), then about ten, then the rest
  const first = tracks.find((e) => (e.manualCues ?? 0) > 0) ?? tracks[0]
  const stages: Array<{ id: Stage; label: string; tracks: ReviewEntry[] }> = [
    { id: 'uno', label: d.soloUnoParaProbar, tracks: first ? [first] : [] },
    { id: 'diez', label: d.unosDiez, tracks: tracks.slice(0, 10) },
    { id: 'todos', label: d.todos2(tracks.length), tracks },
  ]
  const inStages = staged && tracks.length > 1
  const chosen = inStages ? stages.find((x) => x.id === stage)!.tracks : tracks
  const withForeign = chosen.filter((e) => (e.manualCues ?? 0) > 0)
  const nForeign = withForeign.reduce((sum, e) => sum + (e.manualCues ?? 0), 0)

  const write = async () => {
    const keys = chosen.map((e) => e.key)
    setBackupOk(false) // the next write asks again
    setBusy(true)
    setLoopsSaid(null)
    const all = keys.length === tracks.length
    const written = keys.length === 0 || await review.writeKeys(keys)
    if (written && all && state && loopsDue) {
      const look = await reviewApi.loopPlaylistsWrite(expectedLists(state), true)
      const res = look.ok && !hasChanges(look.data) ? look : look.ok ? await reviewApi.loopPlaylistsWrite(expectedLists(state), false) : look
      setLoopsSaid(res.ok ? { ok: true, text: t.loopsEscritas } : { ok: false, text: t.loopsFallaron(res.message) })
    }
    await loops.reload()
    setBusy(false)
  }

  const something = tracks.length > 0 || loopsDue
  const canWrite = backupOk && !review.rekordboxOpen && !busy && !review.writing && !review.cueBusy && something
  return (
    <div data-write-screen style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 1040, width: '100%', margin: '0 auto' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px 18px', flexWrap: 'wrap' }}>
        <Button data-back style={{ border: 'none', padding: 0, color: colors.textDim }} onClick={onBack}>{t.volver}</Button>
        <h1 style={{ margin: 0, fontSize: 22, fontWeight: 800, letterSpacing: '-0.01em' }}>{t.listosParaEscribir}</h1>
      </div>
      <Headline title={t.esperanUnBoton(tracks.length)}>{t.escribeTodo}</Headline>
      {tracks.length === 0 && <div style={dim}>{t.nadaParaEscribir}</div>}
      {chosen.length > 0 && (
        <ul data-write-list style={{ listStyle: 'none', margin: 0, padding: 0, border: `1px solid ${colors.cardBorder}`, borderRadius: 12, background: colors.card, overflow: 'hidden' }}>
          {chosen.map((e) => {
            const names = loopNames(e.contentId)
            return (
              <li key={e.key} data-write-row={e.key} style={{ borderTop: `1px solid ${colors.rowDivider}`, marginTop: -1, padding: '14px 18px', display: 'flex', flexDirection: 'column', gap: 4 }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 20px', justifyContent: 'space-between' }}>
                  <button type="button" data-row-open onClick={() => onOpen(e.key)} style={{ padding: 0, border: 0, background: 'transparent', color: colors.text, fontFamily: 'inherit', fontSize: 14, fontWeight: 700, textAlign: 'left', cursor: 'pointer' }}>{e.name}</button>
                  <span style={dim}>{t.filaCues(e.proposedCues, e.sectionCount ?? 0)}{state ? ` · ${names.length ? t.filaLoops(names.join(', ')) : t.sinPlaylistDeLoops}` : ''}</span>
                </div>
                {e.writeReason && <div data-write-reason style={dim}>{e.writeReason}</div>}
                {replacedCuesWarning(e.manualCues) && <div style={{ fontSize: 12, color: colors.warn, fontWeight: 600 }}>{replacedCuesWarning(e.manualCues)}</div>}
                {(e.padNotes ?? []).map((n) => <div key={n} data-pad-note style={{ fontSize: 12, color: colors.warn }}>{n}</div>)}
              </li>
            )
          })}
        </ul>
      )}
      {inStages && (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
          <span style={faint}>{t.primeraVez}</span>
          {stages.map((x) => <Button key={x.id} kind={stage === x.id ? 'primary' : 'plain'} data-write-stage={x.id} onClick={() => setStage(x.id)}>{x.label}</Button>)}
        </div>
      )}
      {nForeign > 0 && (
        <div style={{ fontSize: 12, color: colors.warn, fontWeight: 600, lineHeight: 1.5 }}>
          {d.hay}{nForeign} {nForeign === 1 ? d.memoryCueQueNoEs : d.memoryCuesQueNoSon}{d.dePhaEn}{withForeign.length} {T.common.elegir.temaTemas(withForeign.length === 1)}{d.marcadosAbajoSeConservanPha}
        </div>
      )}
      {!state && <div style={faint}>{loops.error ?? t.cargando}</div>}
      {tracks.length === 0 && loopsDue && <div style={dim}>{t.soloLoopsTexto}</div>}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'flex-start' }}>
        <div data-rekordbox-state style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 14, color: review.rekordboxOpen ? colors.warn : colors.textDim }}>
          <svg width="18" height="18" viewBox="0 0 16 16" aria-hidden="true">
            <circle cx="8" cy="8" r="8" fill={review.rekordboxOpen ? colors.warn : colors.good} />
            <path d={review.rekordboxOpen ? 'M5 5l6 6M11 5l-6 6' : 'M4.5 8.2l2.4 2.4 4.6-5'} fill="none" stroke={colors.bg} strokeWidth="2" />
          </svg>
          {review.rekordboxOpen ? t.rekordboxAbierto : t.rekordboxCerrado}
        </div>
        {something && (
          <label style={{ display: 'flex', alignItems: 'center', gap: 10, minHeight: 32, fontSize: 14, cursor: 'pointer' }}>
            <input data-write-backup type="checkbox" checked={backupOk} onChange={(e) => setBackupOk(e.target.checked)} style={{ width: 18, height: 18, margin: 0, accentColor: colors.accent }} />
            {t.hiceElBackup}
          </label>
        )}
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '12px 18px' }}>
        {something && (
          <Button kind="primary" data-write-confirm disabled={!canWrite} style={{ minHeight: 52, fontSize: 17, padding: '0 24px' }} onClick={() => void write()}>
            {busy || review.writing ? t.guardando : tracks.length === 0 ? t.actualizarPlaylistsDeLoops : t.escribirEnRekordbox(chosen.length)}
          </Button>
        )}
        <span style={faint}>{t.despuesExporta}</span>
      </div>
      {review.lastWrite && <WriteResult result={review.lastWrite} />}
      {loopsSaid && <div data-loops-result role="status" style={{ fontSize: 13, color: loopsSaid.ok ? colors.good : colors.danger }}>{loopsSaid.text}</div>}
      {review.notice && !review.lastWrite && <div data-review-notice role="status" style={faint}>{review.notice}</div>}
      <UndoLastWrite rekordboxOpen={review.rekordboxOpen} writing={review.writing} writeMarker={review.lastWrite}
        onUndone={() => { review.clearLastWrite(); void review.refresh(); void loops.reload(); onUndone() }} />
    </div>
  )
}
