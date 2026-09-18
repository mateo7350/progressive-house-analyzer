import React from 'react'
import ReactDOM from 'react-dom/client'
import MixTrainerApp from './MixTrainerApp'
import '../dj-ui/poc.css'

document.body.style.background = '#0d0e11'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <MixTrainerApp />
  </React.StrictMode>,
)
