// Faithful port of the CDJ hardware "black screen" box from the Claude
// Design export (`design-export/Entrenador de mezcla CDJ-3000/CDJ Mixing
// Trainer.dc.html`, the deck template inside the `sc-for list="decks"`
// block). Structure, spacing, and colors are copied 1:1 from that export;
// the only intentional change is the waveform/overview canvases, which use
// the new continuous per-pixel renderer instead of the export's inline
// canvas-drawing code.
import type { ReactNode } from 'react'
import CDJWaveform, { type WaveformMode, type WaveformSpan } from './CDJWaveform'
import CDJOverview from './CDJOverview'
import { DetailMarks, OverviewMarks } from './MarkStrip'
import { fmtClock, fmtElapsed, type DeckState } from './mockData'
import type { Marker } from './markers'
import { T } from '../texts'

interface CDJScreenProps {
  deck: DeckState
  mode: WaveformMode
  isMaster: boolean
  /** Optional fixed points (e.g. Mix Trainer question A/B), drawn on both
   * the zoomed waveform and the overview instead of/alongside the live
   * playhead. Undefined for the normal dual-deck POC (unaffected). */
  markers?: Marker[]
  /** The screen may show memory cues: keep the strip above both rails, so turning them off moves nothing. */
  markStrip?: boolean
  /** When true, hides live-playback decorations (playhead, viewport
   * rectangle, played-region dim) on both children. Defaults to false so
   * cdj-poc.html is unaffected. */
  minimal?: boolean
  /** Optional pointer handler (Mix Trainer GAME 2: Pivot Match's click+drag
   * beat selection) - passed straight through to CDJOverview's canvas. See
   * CDJOverview.tsx for the pointer->fraction mapping. Undefined elsewhere
   * (unaffected). */
  onOverviewPointer?: (fracX: number, phase: 'down' | 'move' | 'up') => void
  /** The next five are for «Encastrar fragmentos»; leaving them out changes nothing. The time the header and REMAIN
   * show, when it must not follow the waveform's (there the minute of a mark is never told). */
  clockSeconds?: number
  /** Room for the section squares in the mark strips. */
  markSections?: boolean
  /** Translucent ranges behind the overview's waveform (CDJOverview's own `spans`). */
  overviewSpans?: WaveformSpan[]
  /** Drawn over the overview (it takes no clicks) and right under it. */
  overviewOver?: ReactNode
  overviewUnder?: ReactNode
  /** No «REKORDBOX DATA» tag beside the name: in the game's narrower decks a long name pushed it into the clock. */
  noSourceTag?: boolean
}

const PX_PER_SECOND = 55
const PLAYHEAD_RATIO = 0.27

export default function CDJScreen({ deck, mode, isMaster, markers, markStrip, minimal, onOverviewPointer, clockSeconds, markSections, overviewSpans, overviewOver, overviewUnder, noSourceTag }: CDJScreenProps) {
  const clock = clockSeconds ?? deck.currentTime
  return (
    <div style={{ background: '#1c1e22', border: '1px solid #2a2d33', borderRadius: 6, padding: 10 }}>
      {/* black in both modes, so its text has its own light colour: the app's is dark in light mode */}
      <div style={{ background: '#000', color: '#e8e8ea', borderRadius: 3, padding: '8px 10px 0 10px' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: noSourceTag ? 10 : undefined,
            paddingBottom: 8,
            borderBottom: '1px solid #1c1e22',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
            <div
              style={{
                width: 22,
                height: 22,
                borderRadius: 3,
                background: '#2a2d33',
                flex: 'none',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontSize: 9,
                color: '#888',
              }}
            >
              {T.djUi.cDJScreen.usb}
            </div>
            <div
              style={{
                fontSize: 14,
                fontWeight: 700,
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                maxWidth: 340,
              }}
            >
              ♪ {deck.trackName}
            </div>
            {deck.real && !noSourceTag && (
              <div
                title={T.djUi.cDJScreen.rekordboxAnlz(deck.real.provenance.anlzExtFile)}
                style={{ fontSize: 8, background: '#1f6e5c', color: '#d7fff2', padding: '2px 5px', borderRadius: 2, fontWeight: 700, flex: 'none' }}
              >
                {T.djUi.cDJScreen.rekordboxData}
              </div>
            )}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, fontSize: 12, color: '#c7c9cd', flex: 'none' }}>
            <span style={{ fontFamily: 'ui-monospace,"SF Mono","Courier New",monospace' }}>{fmtElapsed(clock)}</span>
            <span style={{ fontFamily: 'ui-monospace,"SF Mono","Courier New",monospace' }}>{deck.bpm.toFixed(1)}</span>
            <span style={{ fontFamily: 'ui-monospace,"SF Mono","Courier New",monospace' }}>{deck.key}</span>
          </div>
        </div>

        {markStrip && <div style={{ marginTop: 6 }}><DetailMarks markers={markers ?? []} currentTimeSeconds={deck.currentTime} pxPerSecond={PX_PER_SECOND} playheadRatio={PLAYHEAD_RATIO} sections={markSections} /></div>}
        <div style={{ height: 85, marginTop: markStrip ? 0 : 6 }}>
          <CDJWaveform
            source={deck.waveform}
            real={deck.real}
            currentTimeSeconds={deck.currentTime}
            beatTimes={deck.beatTimes}
            phraseSegments={deck.phraseSegments}
            mode={mode}
            pxPerSecond={PX_PER_SECOND}
            playheadRatio={PLAYHEAD_RATIO}
            markers={markers}
            minimal={minimal}
          />
        </div>

        <div style={{ display: 'flex', alignItems: 'stretch', justifyContent: 'space-between', gap: 14, padding: '14px 0 8px' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 10, color: '#8b8f97', minWidth: 44 }}>
            <div>
              {T.djUi.cDJScreen.player}
              <div style={{ fontSize: 14, color: '#e8e8ea', fontWeight: 700 }}>00</div>
            </div>
            <div>
              {T.djUi.cDJScreen.track}
              <div style={{ fontSize: 14, color: '#e8e8ea', fontWeight: 700 }}>{String(deck.trackIndex).padStart(2, '0')}</div>
            </div>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div style={{ fontSize: 9, color: '#8b8f97', letterSpacing: 1 }}>{T.djUi.cDJScreen.remain}</div>
            <div style={{ fontFamily: 'ui-monospace,"SF Mono","Courier New",monospace', fontSize: 30, fontWeight: 700, letterSpacing: 1 }}>
              {fmtClock(deck.durationSeconds - clock)}
            </div>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div style={{ fontSize: 9, color: '#8b8f97', letterSpacing: 1 }}>{T.djUi.cDJScreen.tempo}</div>
            <div style={{ fontFamily: 'ui-monospace,"SF Mono","Courier New",monospace', fontSize: 16, color: '#c7c9cd', marginTop: 6 }}>±0.00%</div>
          </div>
          <div style={{ textAlign: 'right' }}>
            {isMaster && (
              <div
                style={{
                  fontSize: 9,
                  background: '#ff8c1a',
                  color: '#1c0f00',
                  display: 'inline-block',
                  padding: '1px 5px',
                  borderRadius: 2,
                  fontWeight: 700,
                  marginBottom: 2,
                }}
              >
                {T.djUi.cDJScreen.master}
              </div>
            )}
            <div style={{ fontFamily: 'ui-monospace,"SF Mono","Courier New",monospace', fontSize: 34, fontWeight: 700, color: '#ff8c1a', lineHeight: 1 }}>
              {deck.bpm.toFixed(1)}
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, paddingBottom: 8 }}>
          <div style={{ fontSize: 9, background: '#2a2d33', color: '#9a9ea5', padding: '3px 6px', borderRadius: 2, flex: 'none' }}>{T.djUi.cDJScreen.quantize12}</div>
          <div style={{ flex: 1, minWidth: 0 }}>
            {markStrip && <OverviewMarks markers={markers ?? []} durationSeconds={deck.real ? deck.real.meta.durationSeconds : deck.waveform.durationSeconds} onPointer={onOverviewPointer} sections={markSections} />}
            <div style={{ height: 55, position: overviewOver ? 'relative' : undefined }}>
            <CDJOverview source={deck.waveform} real={deck.real} currentTimeSeconds={deck.currentTime} mode={mode} pxPerSecond={PX_PER_SECOND} playheadRatio={PLAYHEAD_RATIO} markers={markers} minimal={minimal} onOverviewPointer={onOverviewPointer} spans={overviewSpans} />
            {overviewOver && <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>{overviewOver}</div>}
            </div>
            {overviewUnder}
          </div>
          <div style={{ textAlign: 'right', flex: 'none' }}>
            <div style={{ fontSize: 9, color: '#8b8f97' }}>{T.djUi.cDJScreen.key}</div>
            <div style={{ fontSize: 20, fontWeight: 700 }}>{deck.key}</div>
          </div>
        </div>
      </div>
    </div>
  )
}
