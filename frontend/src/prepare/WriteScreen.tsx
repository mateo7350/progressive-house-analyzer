// "Listos para escribir": ONE button that writes the cues, the section hot cues and the loop playlists. The list on screen is
// the preview; a confirmation (with the backup box, and in stages: one track, about ten, the rest) stands before anything is
// written. The loop playlists use the same write as their own panel, after the cues, and only when every ready track is written.
import { useState } from 'react'
import { colors } from '../app/theme'
import { expectedLists, hasChanges } from '../library/loopPlaylistsLogic'
import { reviewApi } from './reviewApi'
import { UndoLastWrite } from './UndoLastWrite'
import type { LoopState } from './loopState'
import type { ReviewState } from './reviewState'
import { replacedCuesWarning, sectionPadsSummary, splitArtistTitle, type ReviewEntry } from './reviewLogic'
import { Button, card, dim, faint, Headline } from './ui'
import { T } from '../texts'

interface Props {
  /** The tracks ready to be written. */
  tracks: ReviewEntry[]
  review: ReviewState
  loops: LoopState
  onBack: () => void
  onOpen: (key: string) => void
  onUndone: () => void
}

/** Lists, by name, what is about to be written - nothing is written until the box is ticked and the button pressed. */
function WriteDialog({ tracks, onCancel, onConfirm }: { tracks: ReviewEntry[]; onCancel: () => void; onConfirm: (keys: string[]) => void }) {
  const t = T.prepare.reviewSection
  // first ONE track (preferably one that has cues of the person's own), then about ten, then the rest
  const first = tracks.find((e) => (e.manualCues ?? 0) > 0) ?? tracks[0]
  const stages: Array<{ id: 'uno' | 'diez' | 'todos'; label: string; tracks: ReviewEntry[] }> = [
    { id: 'uno', label: t.soloUnoParaProbar, tracks: first ? [first] : [] },
    { id: 'diez', label: t.unosDiez, tracks: tracks.slice(0, 10) },
    { id: 'todos', label: t.todos2(tracks.length), tracks },
  ]
  const [stage, setStage] = useState<'uno' | 'diez' | 'todos'>(T.common.elegir.unoTodos(tracks.length > 1))
  const [backupOk, setBackupOk] = useState(false)
  const chosen = stages.find((x) => x.id === stage)!.tracks
  const withForeign = chosen.filter((e) => (e.manualCues ?? 0) > 0)
  const nForeign = withForeign.reduce((s, e) => s + (e.manualCues ?? 0), 0)
  return (
    <div role="dialog" aria-modal="true" style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
      <div style={{ background: colors.card, border: `1px solid ${colors.inputBorder}`, borderRadius: 12, padding: 20, width: 'min(560px, 92vw)', maxHeight: '80vh', display: 'flex', flexDirection: 'column', gap: 12 }}>
        {tracks.length > 0 && <div style={{ fontWeight: 800, fontSize: 15 }}>{t.seVanAEscribirDe(chosen.length, T.common.elegir.temaTemas(chosen.length === 1), '')}</div>}
        {tracks.length > 0 && <div style={dim}>{t.esTodoONadaRevisa}</div>}
        {tracks.length > 1 && (
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {stages.map((x) => <Button key={x.id} kind={stage === x.id ? 'primary' : 'plain'} data-write-stage={x.id} onClick={() => setStage(x.id)}>{x.label}</Button>)}
          </div>
        )}
        {nForeign > 0 && (
          <div style={{ fontSize: 12, color: colors.warn, fontWeight: 600, lineHeight: 1.5 }}>
            {t.hay}{nForeign} {nForeign === 1 ? t.memoryCueQueNoEs : t.memoryCuesQueNoSon}{t.dePhaEn}{withForeign.length} {T.common.elegir.temaTemas(withForeign.length === 1)}{t.marcadosAbajoSeConservanPha}
          </div>
        )}
        {chosen.length > 0 && (
          <ol data-write-list style={{ margin: 0, overflowY: 'auto', fontSize: 12, lineHeight: 1.6, border: `1px solid ${colors.rowDivider}`, borderRadius: 8, padding: '8px 8px 8px 30px' }}>
            {chosen.map((e) => (
              <li key={e.key}>
                {e.name || e.key}
                {(e.manualCues ?? 0) > 0 && <span style={{ color: colors.warn, fontWeight: 600 }}>{t.conserva}{e.manualCues} {e.manualCues === 1 ? t.cueQueNoEs : t.cuesQueNoSon}{t.dePha}</span>}
                {sectionPadsSummary(e.sectionPads, e.padNotes) && <div data-pad-note style={{ color: e.padNotes?.length ? colors.warn : colors.textDim }}>{sectionPadsSummary(e.sectionPads, e.padNotes)}</div>}
              </li>
            ))}
          </ol>
        )}
        <label style={{ display: 'flex', gap: 8, alignItems: 'flex-start', fontSize: 12, color: colors.text, cursor: 'pointer', lineHeight: 1.5 }}>
          <input data-write-backup type="checkbox" checked={backupOk} onChange={(e) => setBackupOk(e.target.checked)} style={{ marginTop: 2 }} />
          <span>{t.entiendoQuePhaHaceUna}</span>
        </label>
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <Button data-write-cancel onClick={onCancel}>{t.cancelar}</Button>
          <Button kind="primary" data-write-confirm disabled={!backupOk} style={backupOk ? { background: colors.dangerSolid, borderColor: colors.dangerSolid } : {}} onClick={() => onConfirm(chosen.map((e) => e.key))}>
            {tracks.length === 0 ? T.prepare.preparar.actualizarPlaylistsDeLoops : `${t.escribir}${chosen.length === 1 ? t.esteTema : t.estos(chosen.length)}${t.enRekordbox}`}
          </Button>
        </div>
      </div>
    </div>
  )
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

export default function WriteScreen({ tracks, review, loops, onBack, onOpen, onUndone }: Props) {
  const t = T.prepare.preparar
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [loopsSaid, setLoopsSaid] = useState<{ ok: boolean; text: string } | null>(null)
  const state = loops.state
  // the lists as shown: the write refuses if they are different by then, so nothing is written that was not on screen
  const loopsDue = !!state && state.outdated
  const loopNames = (contentId: string | null) => (state?.playlists ?? []).filter((p) => p.willBeCreated && p.entries.some((e) => e.contentId === contentId)).map((p) => p.name)

  const write = async (keys: string[]) => {
    setConfirming(false)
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

  const canWrite = !review.rekordboxOpen && !busy && !review.writing && !review.cueBusy && (tracks.length > 0 || loopsDue)
  return (
    <div data-write-screen style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 1040, width: '100%', margin: '0 auto' }}>
      <div><Button data-back onClick={onBack}>{t.volver}</Button></div>
      <div style={card}>
        <Headline title={t.esperanUnBoton(tracks.length)}>{t.escribeTodo}</Headline>
        {tracks.length === 0 && <div style={dim}>{t.nadaParaEscribir}</div>}
        {tracks.length > 0 && (
          <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
            {tracks.map((e) => {
              const name = splitArtistTitle(e.name)
              const names = loopNames(e.contentId)
              return (
                <li key={e.key} data-write-row={e.key} style={{ borderTop: `1px solid ${colors.rowDivider}`, padding: '10px 0', display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                  <div style={{ flex: 1, minWidth: 260 }}>
                    <div style={{ fontSize: 14, fontWeight: 700 }}>{name.title} <span style={{ ...faint, fontWeight: 400 }}>{name.artist}</span></div>
                    <div style={faint}>{t.filaCues(e.proposedCues, e.sectionCount ?? 0)}{state ? ` · ${names.length ? t.filaLoops(names.join(', ')) : t.sinPlaylistDeLoops}` : ''}</div>
                    {e.writeReason && <div data-write-reason style={dim}>{e.writeReason}</div>}
                    {replacedCuesWarning(e.manualCues) && <div style={{ fontSize: 12, color: colors.warn, fontWeight: 600 }}>{replacedCuesWarning(e.manualCues)}</div>}
                    {(e.padNotes ?? []).map((n) => <div key={n} data-pad-note style={{ fontSize: 12, color: colors.warn }}>{n}</div>)}
                  </div>
                  <Button data-row-open onClick={() => onOpen(e.key)}>{T.prepare.pasos.ver}</Button>
                </li>
              )
            })}
          </ul>
        )}
        <div style={faint}>{review.rekordboxOpen ? t.rekordboxAbierto : t.rekordboxCerrado}</div>
        {!state && <div style={faint}>{loops.error ?? t.cargando}</div>}
        {tracks.length === 0 && loopsDue && <div style={dim}>{t.soloLoopsTexto}</div>}
        {(tracks.length > 0 || loopsDue) && (
          <div>
            <Button kind="primary" data-write-open disabled={!canWrite} style={{ minHeight: 48, fontSize: 15, padding: '0 22px' }} onClick={() => setConfirming(true)}>
              {busy || review.writing ? t.guardando : tracks.length === 0 ? t.actualizarPlaylistsDeLoops : t.escribirEnRekordbox(tracks.length)}
            </Button>
          </div>
        )}
        <div style={faint}>{t.despuesExporta}</div>
        {review.lastWrite && <WriteResult result={review.lastWrite} />}
        {loopsSaid && <div data-loops-result role="status" style={{ fontSize: 13, color: loopsSaid.ok ? colors.good : colors.danger }}>{loopsSaid.text}</div>}
        {review.notice && <div data-review-notice role="status" style={faint}>{review.notice}</div>}
        <UndoLastWrite rekordboxOpen={review.rekordboxOpen} writing={review.writing} writeMarker={review.lastWrite}
          onUndone={() => { review.clearLastWrite(); void review.refresh(); void loops.reload(); onUndone() }} />
      </div>
      {confirming && <WriteDialog tracks={tracks} onCancel={() => setConfirming(false)} onConfirm={(keys) => void write(keys)} />}
    </div>
  )
}
