// "Marcá dónde empieza cada parte": the 4 transitions between the 5 energy sections, saved together.
//
// A mark is ALWAYS taken from the player's position (the white line), never from a click on a rail: the full-track rail is ~50 px
// for the whole track, so a click there is off by seconds. A click on a rail only MOVES the player.
//
// Keys (only while this step is on screen): Space play/pause, ←/→ 8 bars, 1-4 mark, N = the track does not have the selected
// part, Enter = save. Typing in a field is never hijacked.
import { useEffect, useMemo, useRef, useState } from 'react'
import * as m from 'motion/react-m'
import { colors, transitionOf } from '../app/theme'
import { isScreenCovered } from '../app/coveredScreen'
import TrackPlayer, { type TrackPlayerHandle } from './TrackPlayer'
import { reviewApi } from './reviewApi'
import { holding, type Hold } from './reviewState'
import {
  SECTION_TRANSITIONS, barAtMs, closeMarkWarning, emptySectionDraft, mmSs, sectionBands, sectionDraftFromSaved, sectionLandedMessage,
  sectionOrderErrors, sectionsComplete, sectionsHaveOrderError, snapMark, draftOnGrid, type ReviewEntry, type ReviewPreview, type SectionDraft,
} from './reviewLogic'
import { Bar, faint, Headline, Kbd } from './ui'
import { Button } from '../app/ui/Button'
import { T } from '../texts'
import { Notice } from '../app/Notice'
import { Pause, Play, TriangleAlert } from '../app/ui/icons'

export default function SectionsStep({ entry, preview, holdList, locked, onSaved, calculating = false }: {
  entry: ReviewEntry; preview: ReviewPreview | null; holdList: Hold
  /** the plan is still being calculated: said next to the button, marking goes on */
  calculating?: boolean
  /** what was marked is being saved or read back: nothing here can be pressed */
  locked: boolean
  onSaved: (unchanged: boolean) => void
}) {
  const t = T.prepare.preparar
  const names = [t.elBuildUp, t.elMain, t.elBuildDown, t.elOutro]
  const player = useRef<TrackPlayerHandle>(null)
  const [draft, setDraft] = useState<SectionDraft>(emptySectionDraft)
  const [selected, setSelected] = useState(0)
  const [seconds, setSeconds] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [closeMark, setCloseMark] = useState<{ i: number; ms: number; text: string } | null>(null) // waiting for "¿seguro?"
  const [error, setError] = useState<string | null>(null)
  const [justPlaced, setJustPlaced] = useState<number | null>(null) // the one mark that appears with a movement
  const baseline = useRef<string | null>(null)
  const grid = preview?.grid ?? []

  // Every mark is kept on the server the moment it is made (sectionDrafts.ts): leaving, closing or a crash lose nothing.
  // `kept` = what was left unsaved last time (undefined while it is being read).
  const [kept, setKept] = useState<SectionDraft | null | undefined>(undefined)
  const writing = useRef<Promise<unknown>>(Promise.resolve()) // one after another: the last mark wins
  const keep = (next: SectionDraft | null) => {
    const id = entry.contentId
    if (id) writing.current = writing.current.then(() => reviewApi.keepSectionDraft(id, next))
  }
  useEffect(() => {
    let alive = true
    const id = entry.contentId
    if (!id) return
    void reviewApi.sectionDraft(id).then((res) => { if (alive) setKept(res.ok ? res.data.draft : null) })
    return () => { alive = false }
  }, [entry.contentId])

  // the saved marks (or the ones left unsaved) become the draft ONCE (never overwriting marks being taken)
  useEffect(() => {
    if (baseline.current !== null || kept === undefined || !preview?.sections || preview.grid.length === 0) return
    const saved = sectionDraftFromSaved(preview.sections.slots, preview.grid)
    baseline.current = JSON.stringify(saved)
    const shown = kept ? draftOnGrid(kept, preview.grid) : saved
    setDraft(shown)
    const open = SECTION_TRANSITIONS.findIndex((tr) => shown[tr.tipo].status === 'sin_marcar')
    if (open >= 0) setSelected(open)
  }, [preview, kept])

  const unavailable = !preview ? t.cargandoElTrack : grid.length === 0 ? t.sinGrillaParaMarcar : null
  const errors = sectionOrderErrors(draft)
  const orderBad = sectionsHaveOrderError(draft)
  const missing = SECTION_TRANSITIONS.filter((tr) => draft[tr.tipo].status === 'sin_marcar').length
  const canSave = sectionsComplete(draft) && !orderBad && !locked && !closeMark

  const selectNext = (next: SectionDraft) => {
    const i = SECTION_TRANSITIONS.findIndex((tr) => next[tr.tipo].status === 'sin_marcar')
    if (i >= 0) setSelected(i)
  }
  const set = (i: number, slot: SectionDraft[keyof SectionDraft]) => {
    const next = { ...draft, [SECTION_TRANSITIONS[i]!.tipo]: slot }
    setCloseMark(null)
    setError(null)
    setDraft(next)
    selectNext(next)
    keep(next)
  }
  const place = (i: number, ms: number) => {
    set(i, { status: 'marcado', ms })
    setJustPlaced(i)
    setMessage(sectionLandedMessage(SECTION_TRANSITIONS[i]!.label, ms, barAtMs(grid, ms)))
  }
  const mark = (i: number) => {
    if (unavailable) return
    const snapped = snapMark(seconds * 1000, grid)
    if (!snapped) return
    const text = closeMarkWarning(draft, SECTION_TRANSITIONS[i]!.tipo, snapped.ms, grid)
    setSelected(i)
    if (text) { setMessage(null); setCloseMark({ i, ms: snapped.ms, text }) }
    else place(i, snapped.ms)
  }
  const noExiste = (i: number) => {
    set(i, { status: 'no_existe' })
    setJustPlaced(i)
    setMessage(T.prepare.reviewSection.esteTemaNoLaTiene(SECTION_TRANSITIONS[i]!.label))
  }
  const clear = (i: number) => {
    set(i, { status: 'sin_marcar' })
    setSelected(i)
    setMessage(null)
  }
  const save = async () => {
    const contentId = entry.contentId
    if (!contentId || !canSave) return
    setError(null)
    const items = SECTION_TRANSITIONS.map((tr) => {
      const s = draft[tr.tipo]
      return s.status === 'marcado' ? { tipo: tr.tipo, answer: 'marcado' as const, seconds: s.ms / 1000 } : { tipo: tr.tipo, answer: 'no_existe' as const }
    })
    await writing.current // a draft still on its way must not arrive after the save that clears it
    // saved as they already were: nothing to wait for (the server only clears the draft)
    if (JSON.stringify(draft) === baseline.current) {
      void reviewApi.saveSections(contentId, items)
      onSaved(true)
      return
    }
    const res = await holding(holdList(contentId, 'secciones'), () => reviewApi.saveSections(contentId, items))
    if (!res.ok) { setError(t.noSePudoGuardar(res.message)); return }
    baseline.current = JSON.stringify(draft)
    onSaved(false)
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isScreenCovered()) return
      const el = e.target as HTMLElement | null
      if (el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable)) return
      if (locked || e.ctrlKey || e.metaKey || e.altKey) return
      const onButton = el?.tagName === 'BUTTON'
      if (e.key === ' ') { if (onButton) return; e.preventDefault(); player.current?.toggle() }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); player.current?.jumpBars(-1) }
      else if (e.key === 'ArrowRight') { e.preventDefault(); player.current?.jumpBars(1) }
      else if (e.key >= '1' && e.key <= '4') { e.preventDefault(); mark(Number(e.key) - 1) }
      else if (e.key === 'Escape' && closeMark) { e.preventDefault(); setCloseMark(null) }
      else if (e.key === 'n' || e.key === 'N') { e.preventDefault(); noExiste(selected) }
      else if (e.key === 'Enter' && !onButton) { e.preventDefault(); void save() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const durationMs = grid.length ? grid[grid.length - 1]![0] : 0
  const layer = useMemo(() => ({
    bands: sectionBands(draft, durationMs),
    marks: SECTION_TRANSITIONS.flatMap((tr) => { const s = draft[tr.tipo]; return s.status === 'marcado' ? [{ ms: s.ms, letter: tr.pad }] : [] }),
  }), [draft, durationMs])

  return (
    <div data-sections-step style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Headline title={t.seccionesTitulo}>{t.seccionesTexto}</Headline>
      <TrackPlayer ref={player} entry={entry} preview={preview} sections={layer} onSeconds={setSeconds} onPlayingChange={setPlaying} />
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
        <Button kind="primary" data-play onClick={() => player.current?.toggle()}>{playing ? <Pause /> : <Play />}{playing ? t.pausar : t.escuchar} <Kbd>{t.espacio}</Kbd></Button>
        <Button data-jump="-1" disabled={!!unavailable} onClick={() => player.current?.jumpBars(-1)}><Kbd>←</Kbd> {t.atras8}</Button>
        <Button data-jump="1" disabled={!!unavailable} onClick={() => player.current?.jumpBars(1)}>{t.adelante8} <Kbd>→</Kbd></Button>
        {durationMs > 0 && <span style={{ ...faint }}>{t.posicionDe(mmSs(seconds), mmSs(durationMs / 1000))}</span>}
      </div>
      {unavailable && <Notice kind="warn" style={{ fontSize: 12 }}>{unavailable}</Notice>}
      {!preview && <Bar />}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
        {SECTION_TRANSITIONS.map((tr, i) => {
          const s = draft[tr.tipo]
          const err = errors[tr.tipo]
          return (
            <div key={tr.tipo} data-section-slot={tr.tipo} data-status={s.status} onClick={() => setSelected(i)}
              style={{ flex: '1 1 190px', padding: '12px 14px', borderRadius: 10, border: `1px solid ${err ? colors.text : selected === i ? colors.limeEdge : colors.cardBorder}`, boxShadow: `0 0 0 1px ${err ? colors.text : selected === i ? colors.limeEdge : 'transparent'}`, transition: transitionOf('border-color', 'box-shadow'), background: err ? colors.selected : colors.card, display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontWeight: 700, fontSize: 13 }}>
                <span>{t.empieza(names[i]!)}</span><Kbd>{i + 1}</Kbd>
              </div>
              {s.status === 'sin_marcar' ? (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <Button data-section-mark disabled={!!unavailable} style={{ flex: '1 1 auto' }} onClick={(ev) => { ev.stopPropagation(); mark(i) }}>{t.marcarAca}</Button>
                  <Button data-section-none style={{ border: 'none', color: colors.textDim, padding: '0 8px' }} onClick={(ev) => { ev.stopPropagation(); noExiste(i) }}>{t.noTiene}</Button>
                </div>
              ) : (
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, minHeight: 36 }}>
                  <m.span key={s.status === 'no_existe' ? s.status : s.ms} data-section-value initial={justPlaced === i ? { opacity: 0, y: 8 } : false} animate={{ opacity: 1, y: 0 }}
                    style={{ fontSize: 17, fontWeight: 800 }}>{s.status === 'no_existe' ? t.noTiene : mmSs(s.ms / 1000)}</m.span>
                  <Button data-section-change style={{ border: 'none', textDecoration: 'underline', padding: '0 4px' }} onClick={(ev) => { ev.stopPropagation(); clear(i) }}>{t.cambiar}</Button>
                </div>
              )}
              {err && <Notice kind="error" data-section-error style={{ fontSize: 12 }}>{err}</Notice>}
            </div>
          )
        })}
      </div>
      {closeMark && (
        <div data-section-confirm role="alertdialog" aria-label={T.prepare.sectionsPanel.marcasMuyJuntas} style={{ fontSize: 13, fontWeight: 600, background: colors.selected, padding: '8px 12px', borderRadius: 8, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <TriangleAlert aria-hidden />
          <span>{closeMark.text}</span>
          <Button data-section-confirm-yes onClick={() => place(closeMark.i, closeMark.ms)}>{t.siMarcarAhi}</Button>
          <Button data-section-confirm-no onClick={() => setCloseMark(null)}>{t.no} <Kbd>{t.esc}</Kbd></Button>
        </div>
      )}
      {message && !closeMark && <div data-section-landed role="status" style={{ fontSize: 13, color: colors.textDim }}>{message}</div>}
      <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
        <Button kind="primary" data-sections-save disabled={!canSave} onClick={() => void save()}>{t.guardarYSeguir}</Button>
        <span style={{ ...faint, color: orderBad ? colors.text : colors.textFaint, fontWeight: orderBad ? 700 : 400 }}>{orderBad ? t.marcaRompeElOrden : t.faltanMarcas(missing)}</span>
        {calculating && <span data-still-calculating style={{ ...faint, marginLeft: 'auto' }}>{t.sigueCalculando}</span>}
      </div>
      {error && <Notice kind="error" data-sections-result role="status" style={{ fontSize: 13 }}>{error}</Notice>}
    </div>
  )
}
