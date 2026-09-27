import React from 'react'
import ReactDOM from 'react-dom/client'
import AppShell from './AppShell'
// Mix Trainer's CDJWaveform/CDJOverview canvases (src/dj-ui/) rely on
// .cdj-waveform-canvas/.cdj-overview-canvas { display:block; width:100%;
// height:100% } from this stylesheet to size themselves against their
// container. Every standalone Mix Trainer entry (mix-trainer-main.tsx,
// each game's own *-main.tsx) already imports it; app-main.tsx was the one
// entry point that didn't, so a canvas mounted via app.html fell back to
// the browser's default inline canvas box instead of filling its
// container - correct-looking on the very first paint (before anything
// depends on the real size), then visibly wrong once CDJWaveform's own
// resize-on-redraw effect (which fires on every currentTimeSeconds tick
// once Play starts) kept re-measuring that same wrong box.
import '../dj-ui/poc.css'
import './motion.css'

document.body.style.background = 'oklch(0.16 0.012 250)'
document.body.style.margin = '0'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <AppShell />
  </React.StrictMode>,
)
