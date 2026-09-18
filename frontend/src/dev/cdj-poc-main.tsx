import React from 'react'
import ReactDOM from 'react-dom/client'
import CdjScreenPocPage from './CdjScreenPocPage'
import '../dj-ui/poc.css'

document.body.classList.add('cdj-poc-body')

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <CdjScreenPocPage />
  </React.StrictMode>,
)
