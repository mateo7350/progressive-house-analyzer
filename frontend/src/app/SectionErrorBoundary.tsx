// One error boundary PER SECTION (quality gate, 2026-11-13). A render/effect crash in Library, Discover, Prepare,
// Mix Trainer or Settings now shows the actual error inside that section only (the sidebar and the other
// sections keep working) instead of unmounting the whole app to a blank screen, and a "Copiar detalle" button puts
// everything needed to report it on the clipboard: section, time, error + stack, React component stack, the
// currently selected track and the last API contract failure.
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { getLastApiError } from '../api/client'
import { buttonPrimary, buttonSecondary, colors, FONT_MONO } from './theme'

export interface ErrorContext {
  selectedTrackKey: string | null
  selectedTrackName: string | null
}

interface Props {
  section: string
  /** Read at the moment the error is captured / copied, so it reflects what was selected when it broke. */
  getContext: () => ErrorContext
  children: ReactNode
}

interface State {
  error: Error | null
  componentStack: string | null
  context: ErrorContext | null
  occurredAt: string | null
  copied: boolean
}

export function buildErrorDetail(section: string, error: Error, componentStack: string | null, context: ErrorContext | null, occurredAt: string | null): string {
  const api = getLastApiError()
  return JSON.stringify(
    {
      section,
      occurredAt,
      url: typeof location !== 'undefined' ? location.href : null,
      selectedTrack: context,
      error: { name: error.name, message: error.message, stack: error.stack ?? null },
      componentStack,
      lastApiError: api ? { kind: api.kind, url: api.url, status: api.status, detail: api.detail } : null,
    },
    null,
    2,
  )
}

export default class SectionErrorBoundary extends Component<Props, State> {
  state: State = { error: null, componentStack: null, context: null, occurredAt: null, copied: false }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error, occurredAt: new Date().toISOString(), copied: false }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    let context: ErrorContext | null = null
    try { context = this.props.getContext() } catch { context = null }
    this.setState({ componentStack: info.componentStack ?? null, context })
    console.error(`[SectionErrorBoundary:${this.props.section}]`, error, info.componentStack)
  }

  private copy = async (): Promise<void> => {
    const { error, componentStack, context, occurredAt } = this.state
    if (!error) return
    const text = buildErrorDetail(this.props.section, error, componentStack, context, occurredAt)
    try {
      await navigator.clipboard.writeText(text)
      this.setState({ copied: true })
    } catch {
      // Clipboard can be unavailable (permissions / insecure context): select the text so Ctrl+C still works.
      const el = document.getElementById(`pha-error-detail-${this.props.section}`)
      if (el) {
        const range = document.createRange()
        range.selectNodeContents(el)
        const sel = window.getSelection()
        sel?.removeAllRanges()
        sel?.addRange(range)
      }
    }
  }

  private retry = (): void => {
    this.setState({ error: null, componentStack: null, context: null, occurredAt: null, copied: false })
  }

  render(): ReactNode {
    const { error, componentStack, context, occurredAt, copied } = this.state
    if (!error) return this.props.children
    const detail = buildErrorDetail(this.props.section, error, componentStack, context, occurredAt)
    return (
      <div data-testid="section-error" role="alert" style={{ padding: 24, maxWidth: 900 }}>
        <div style={{ fontSize: 16, fontWeight: 700, color: colors.danger, marginBottom: 6 }}>Algo se rompió en «{this.props.section}»</div>
        <div style={{ fontSize: 13, color: colors.textDim, marginBottom: 12 }}>
          El resto de la app sigue funcionando. {context?.selectedTrackName ? `Track seleccionado: ${context.selectedTrackName}. ` : ''}
          Tocá «Copiar detalle» y pegámelo.
        </div>
        <div style={{ fontSize: 13, color: colors.text, marginBottom: 12, wordBreak: 'break-word' }}>{error.name}: {error.message}</div>
        <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
          <button type="button" data-testid="copy-error-detail" onClick={() => void this.copy()} style={buttonPrimary}>{copied ? 'Copiado ✓' : 'Copiar detalle'}</button>
          <button type="button" onClick={this.retry} style={buttonSecondary}>Reintentar</button>
        </div>
        <pre id={`pha-error-detail-${this.props.section}`} style={{ fontFamily: FONT_MONO, fontSize: 11, color: colors.textFaint, whiteSpace: 'pre-wrap', wordBreak: 'break-all', maxHeight: 260, overflowY: 'auto', margin: 0 }}>{detail}</pre>
      </div>
    )
  }
}
