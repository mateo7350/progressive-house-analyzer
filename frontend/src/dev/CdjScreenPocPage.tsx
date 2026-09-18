// Faithful port of the Claude Design export's top-level layout
// (design-export/Entrenador de mezcla CDJ-3000/CDJ Mixing Trainer.dc.html):
// title + RESET button row, status line, then Deck A / Deck B SIDE BY SIDE.
// The only intentional deviations from the export are the waveform/overview
// canvases (new continuous per-pixel renderer) — layout, spacing, colors,
// and the play/launch interaction are copied as closely as inline-style
// JSX allows.
import { useEffect, useRef, useState } from 'react'
import DeckColumn from './DeckColumn'
import { makeDeckState, TRACKS, type DeckState } from '../dj-ui/mockData'
import type { WaveformMode } from '../dj-ui/CDJWaveform'
import { loadRealTrackWaveform } from '../data/realWaveformData'

interface State {
  A: DeckState
  B: DeckState
  launchBeat: number | null
}

export default function CdjScreenPocPage() {
  const [state, setState] = useState<State>(() => {
    const A = makeDeckState(0, 'threeBand', 0)
    A.playing = true
    const B = makeDeckState(1, 'threeBand', 5000)
    return { A, B, launchBeat: null }
  })
  const stateRef = useRef(state)
  stateRef.current = state

  useEffect(() => {
    const interval = setInterval(() => {
      setState((s) => {
        const next: Partial<State> = {}
        ;(['A', 'B'] as const).forEach((id) => {
          const d = s[id]
          if (!d.playing) {
            next[id] = d
            return
          }
          let t = d.currentTime + 0.05
          let playing = true
          if (t >= d.durationSeconds) {
            t = d.durationSeconds
            playing = false
          }
          next[id] = { ...d, currentTime: t, playing }
        })
        return { ...s, ...next } as State
      })
    }, 50)

    const onKey = (e: KeyboardEvent) => {
      if (e.code !== 'Space') return
      e.preventDefault()
      const s = stateRef.current
      if (s.B.playing || s.B.currentTime > 0) return
      const beat = s.A.currentTime / (60 / s.A.bpm)
      setState((prev) => ({ ...prev, B: { ...prev.B, playing: true }, launchBeat: beat }))
    }
    window.addEventListener('keydown', onKey)

    return () => {
      clearInterval(interval)
      window.removeEventListener('keydown', onKey)
    }
  }, [])

  // Fetch real Rekordbox ANLZ data (PWV3/PWV4/PWV5) for whichever track is
  // loaded on each deck, when available. This never invents data: tracks
  // without an export (e.g. closure/coaster, not exported yet) simply keep
  // real=null and fall back to the synthetic mock waveform.
  useEffect(() => {
    let cancelled = false
    const trackIndexAtFetch = state.A.trackIndex
    const track = TRACKS[trackIndexAtFetch]
    if (track.hasRealData) {
      loadRealTrackWaveform(track.id).then((real) => {
        if (cancelled || !real) return
        setState((s) =>
          s.A.trackIndex !== trackIndexAtFetch
            ? s
            : { ...s, A: { ...s.A, real, trackName: real.meta.title, artist: real.meta.artist, bpm: real.meta.bpm, key: real.meta.key, durationSeconds: real.meta.durationSeconds } },
        )
      })
    }
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.A.trackIndex])

  useEffect(() => {
    let cancelled = false
    const trackIndexAtFetch = state.B.trackIndex
    const track = TRACKS[trackIndexAtFetch]
    if (track.hasRealData) {
      loadRealTrackWaveform(track.id).then((real) => {
        if (cancelled || !real) return
        setState((s) =>
          s.B.trackIndex !== trackIndexAtFetch
            ? s
            : { ...s, B: { ...s.B, real, trackName: real.meta.title, artist: real.meta.artist, bpm: real.meta.bpm, key: real.meta.key, durationSeconds: real.meta.durationSeconds } },
        )
      })
    }
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.B.trackIndex])

  const resetAll = () => {
    setState((s) => {
      const A = makeDeckState(s.A.trackIndex, s.A.skin, 0)
      A.playing = true
      const B = makeDeckState(s.B.trackIndex, s.B.skin, 5000)
      return { A, B, launchBeat: null }
    })
  }

  const onTrackChange = (id: 'A' | 'B', trackIndex: number) => {
    setState((s) => {
      const nd = makeDeckState(trackIndex, s[id].skin, id === 'A' ? 0 : 5000)
      const patch: Partial<State> = { [id]: nd }
      if (id === 'B') patch.launchBeat = null
      return { ...s, ...patch } as State
    })
  }

  const onSkinChange = (id: 'A' | 'B', skin: WaveformMode) => {
    setState((s) => ({ ...s, [id]: { ...s[id], skin } }))
  }

  const footerStatus = (id: 'A' | 'B') => {
    const d = state[id]
    if (id === 'A') return d.playing ? 'REPRODUCIENDO' : d.currentTime >= d.durationSeconds ? 'FINALIZADO' : 'EN PAUSA'
    return d.playing ? 'REPRODUCIENDO' : d.currentTime > 0 ? 'FINALIZADO' : 'EN ESPERA — pulsa SPACE'
  }

  let statusLine: string
  let launchIndicatorColor: string
  if (state.launchBeat == null) {
    statusLine = 'Track A reproduciendo. Pulsa la barra espaciadora para lanzar Track B cuando la frase coincida.'
    launchIndicatorColor = '#ff9d42'
  } else {
    const bar = state.launchBeat / 4 + 1
    statusLine = `Track B lanzado en el beat ${state.launchBeat.toFixed(2)} de Track A (bar ${bar.toFixed(2)}).`
    launchIndicatorColor = '#3ba7ff'
  }

  return (
    <div style={{ minHeight: '100vh', background: '#0d0e11', fontFamily: 'Helvetica,Arial,sans-serif', color: '#e8e8ea', padding: '28px 24px 40px', boxSizing: 'border-box' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 16, maxWidth: 1500, margin: '0 auto 18px', flexWrap: 'wrap' }}>
        <div>
          <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: 0.5 }}>CDJ MIXING TRAINER</div>
          <div style={{ fontSize: 12, color: '#8b8f97', marginTop: 2 }}>
            Phrase / quadrature matching — lanza Track B con la barra espaciadora en el momento correcto
          </div>
        </div>
        <button
          onClick={resetAll}
          style={{ background: '#24262b', border: '1px solid #3a3d44', color: '#e8e8ea', fontSize: 12, fontWeight: 700, letterSpacing: 0.5, padding: '10px 18px', borderRadius: 4, cursor: 'pointer' }}
        >
          RESET
        </button>
      </div>

      <div
        style={{
          maxWidth: 1500,
          margin: '0 auto 14px',
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          fontSize: 12,
          color: '#c7c9cd',
          background: '#17181b',
          border: '1px solid #2a2d33',
          borderRadius: 4,
          padding: '10px 14px',
        }}
      >
        <span style={{ width: 8, height: 8, borderRadius: '50%', background: launchIndicatorColor, flex: 'none' }} />
        <span>{statusLine}</span>
      </div>

      <div style={{ maxWidth: 1500, margin: '0 auto', display: 'flex', gap: 20, flexWrap: 'wrap', alignItems: 'flex-start' }}>
        <DeckColumn
          id="A"
          accent="#3ba7ff"
          isMaster
          deck={state.A}
          footerStatus={footerStatus('A')}
          onTrackChange={(i) => onTrackChange('A', i)}
          onSkinChange={(skin) => onSkinChange('A', skin)}
        />
        <DeckColumn
          id="B"
          accent="#ff9d42"
          isMaster={false}
          deck={state.B}
          footerStatus={footerStatus('B')}
          onTrackChange={(i) => onTrackChange('B', i)}
          onSkinChange={(skin) => onSkinChange('B', skin)}
        />
      </div>
    </div>
  )
}
