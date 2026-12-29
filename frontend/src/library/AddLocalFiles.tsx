// "Agregar archivos" (2026-10-14): the person's own WAV/AIFF files, without going through Discover/Bandcamp. One form per
// file, never a shared batch form: title/artist come pre-filled from the WAV's own RIFF INFO tags when present, rating,
// colour and playlist are always asked, same as Discover.
import { useRef, useState } from 'react'
import { apiFetchJson, apiTry } from '../api/client'
import { AddLocalFilesSchema, QueueAddSchema, WaveformEnvelopeSchema } from '../api/phaSchemas'
import { cardStyle, colors, dotEdge, inputStyle, REKORDBOX_COLOR_HEX } from '../app/theme'
import { isMissingArtist, trackLabel } from '../app/trackLabel'
import { colourWord } from '../prepare/writeScreenLogic'
import PreviewWaveform from '../discover/PreviewWaveform'
import LoadingIndicator from '../app/LoadingIndicator'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { Star } from '../app/ui/icons'
import { ErrorBox } from '../app/ui/ErrorBox'
import DestinationPicker, { useDestinations } from './DestinationPicker'
import { destinationValue, NO_DESTINATION, type DestinationDraft } from './destinationLogic'
import { readLocalAudioTags } from './localWavTags'
import { T } from '../texts'

interface Pending { file: File; title: string; artist: string }
interface Draft { title: string; artist: string; rating: number | null; color: string | null; destination: DestinationDraft }

/** The button's action (`choose`) and the form it opens (`form`, null when nothing is being added). */
export function useLocalFiles(onAdded: () => void) {
  const input = useRef<HTMLInputElement>(null)
  const [queue, setQueue] = useState<Pending[]>([])
  const [index, setIndex] = useState(0)
  const [draft, setDraft] = useState<Draft>({ title: '', artist: '', rating: null, color: null, destination: NO_DESTINATION })
  const [phase, setPhase] = useState<'idle' | 'editing' | 'uploading'>('idle')
  const [error, setError] = useState('')
  const destinations = useDestinations()
  // Waveform preview: asked for as soon as the form opens (the file is already local). Best-effort: a failed preview
  // never blocks adding the file.
  const [wave, setWave] = useState<{ envelope: number[]; durationMs: number } | null>(null)
  const [waveLoading, setWaveLoading] = useState(false)

  const loadWave = async (file: File) => {
    setWaveLoading(true)
    try {
      const res = await apiTry('/api/library/preview-waveform', WaveformEnvelopeSchema, {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream', 'X-PHA-Filename': encodeURIComponent(file.name) },
        rawBody: file,
      })
      const data = res.ok ? res.data : null
      if (data?.ok && data.envelope && typeof data.durationMs === 'number') setWave({ envelope: data.envelope, durationMs: data.durationMs })
    } finally {
      setWaveLoading(false)
    }
  }

  const openAt = (list: Pending[], at: number) => {
    const target = list[at]
    if (!target) return
    setIndex(at)
    setDraft({ title: target.title, artist: target.artist, rating: null, color: null, destination: NO_DESTINATION })
    setPhase('editing')
    setError('')
    setWave(null)
    void loadWave(target.file)
  }

  const pick = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    const list = await Promise.all(Array.from(files).map(async (file) => {
      const tags = await readLocalAudioTags(file)
      return { file, title: tags.title ?? '', artist: tags.artist ?? '' }
    }))
    setQueue(list)
    openAt(list, 0)
  }

  const cancel = () => {
    setQueue([])
    setIndex(0)
    setPhase('idle')
    setError('')
    setWave(null)
  }

  const destination = destinationValue(draft.destination)
  const complete = draft.rating !== null && !!draft.color && !!destination

  const confirm = async () => {
    const current = queue[index]
    if (draft.rating === null || !draft.color || !destination || !current) return
    setPhase('uploading')
    setError('')
    try {
      const res = await apiFetchJson('/api/library/add-local-files', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-PHA-Filename': encodeURIComponent(current.file.name),
          'X-PHA-Title': encodeURIComponent(draft.title),
          'X-PHA-Artist': encodeURIComponent(isMissingArtist(draft.artist) ? '' : draft.artist),
          'X-PHA-Rating': encodeURIComponent(String(draft.rating)),
          'X-PHA-Color': encodeURIComponent(draft.color),
          'X-PHA-Destination': encodeURIComponent(destination),
        },
        rawBody: current.file,
      })
      const body = AddLocalFilesSchema.parse(res.json ?? {})
      if (!res.ok) throw new Error(body.message || body.error || T.library.libraryView.http(res.status))
      // the same automatic "Enviar a Rekordbox" a Discover import gets: just another way a track enters PHA
      const registryTrackId = body.registry?.registryTrackId ?? null
      if (registryTrackId) {
        void apiTry('/api/tracks/send-queue/add', QueueAddSchema, { method: 'POST', body: { items: [{ registryTrackId, label: trackLabel(draft.artist, draft.title) }] } })
      }
      onAdded()
      if (index + 1 >= queue.length) cancel()
      else openAt(queue, index + 1)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setPhase('editing')
    }
  }

  const current = queue[index]
  const form = phase !== 'idle' && current ? (
    <div data-add-files style={{ ...cardStyle, padding: 16, borderRadius: 12, marginBottom: 16 }}>
      <div style={{ fontWeight: 700, marginBottom: 8 }}>{T.library.libraryView.agregarArchivoDe(index + 1, queue.length, current.file.name)}</div>
      {error && <ErrorBox what={T.library.biblio.noSeAgregoArchivo} still={T.library.biblio.archivoSigue} detail={error} onRetry={() => void confirm()} style={{ marginBottom: 8 }} />}
      {waveLoading && <div style={{ fontSize: 12, color: colors.textFaint, marginBottom: 8 }}>{T.library.libraryView.generandoFormaDeOnda}</div>}
      {wave && (
        <div style={{ maxWidth: 560, marginBottom: 10 }}>
          <PreviewWaveform envelope={wave.envelope} durationSeconds={wave.durationMs / 1000} height={32} />
        </div>
      )}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 420, fontSize: 13 }}>
        <input aria-label={T.library.libraryView.titulo} placeholder={T.library.libraryView.titulo} value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} style={inputStyle} />
        <input aria-label={T.library.libraryView.artista} placeholder={T.library.libraryView.artista} value={draft.artist} onChange={(e) => setDraft({ ...draft, artist: e.target.value })} style={inputStyle} />
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{ display: 'flex', gap: 1 }}>
            {[1, 2, 3, 4, 5].map((n) => (
              <button type="button" key={n} aria-label={'★'.repeat(n)} aria-pressed={draft.rating === n} onClick={() => setDraft({ ...draft, rating: n })}
                style={{ width: 28, height: 28, display: 'grid', placeItems: 'center', background: 'transparent', border: 'none', cursor: 'pointer', padding: 0, color: (draft.rating ?? 0) >= n ? colors.text : colors.checkBorder }}><Star fill="currentColor" /></button>
            ))}
          </div>
          <div style={{ width: 1, height: 14, background: colors.cardBorder, flex: 'none' }} />
          <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
            {Object.keys(REKORDBOX_COLOR_HEX).map((col) => (
              <button type="button" key={col} title={colourWord(col)} aria-label={colourWord(col)} aria-pressed={draft.color === col} onClick={() => setDraft({ ...draft, color: draft.color === col ? null : col })}
                style={{ width: 16, height: 16, borderRadius: '50%', background: REKORDBOX_COLOR_HEX[col], border: draft.color === col ? `2px solid ${colors.text}` : '2px solid transparent', boxShadow: dotEdge, cursor: 'pointer', padding: 0 }} />
            ))}
          </div>
        </div>
        <DestinationPicker value={draft.destination} onChange={(d) => setDraft((now) => ({ ...now, destination: d }))} destinations={destinations} />
        {!complete && <Notice kind="warn" style={{ fontSize: 12 }}>{T.library.destinationPicker.missingInAdd}</Notice>}
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Button kind="primary" disabled={!complete || phase === 'uploading'} onClick={() => void confirm()}>
            {index + 1 < queue.length ? T.library.libraryView.confirmarYSeguir : T.library.libraryView.confirmar}
          </Button>
          <Button disabled={phase === 'uploading'} onClick={cancel}>{T.library.libraryView.cancelar}</Button>
          {phase === 'uploading' && <LoadingIndicator label={T.library.libraryView.agregando} />}
        </div>
      </div>
    </div>
  ) : null

  const field = (
    <input ref={input} type="file" multiple accept=".wav,.aiff,.aif" style={{ display: 'none' }}
      onChange={(e) => { void pick(e.target.files); e.target.value = '' }} />
  )
  return { choose: () => input.current?.click(), field, form }
}
