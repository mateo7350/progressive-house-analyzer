import { useState, type HTMLAttributes } from 'react'
import { colors } from '../theme'
import { Notice } from '../Notice'
import { Button } from './Button'
import { T } from '../../texts'

/** An error, the same way everywhere: what happened, what still works and «Probar otra vez». The technical words are not
 *  on screen: «Copiar detalle» takes them. */
export function ErrorBox({ what, still, detail, onRetry, style, ...rest }: { what: string; still?: string | undefined; detail?: string | undefined; onRetry?: (() => void) | undefined } & HTMLAttributes<HTMLDivElement>) {
  const [copied, setCopied] = useState(false)
  const t = T.app.errorBox
  return (
    <div {...rest} role="alert" style={{ boxSizing: 'border-box', minWidth: 0, border: `1px solid ${colors.buttonBorder}`, borderRadius: 10, padding: '10px 14px', fontSize: 13, ...style }}>
      <Notice kind="error"><b>{what}</b>{still && <span style={{ display: 'block', color: colors.textDim }}>{still}</span>}</Notice>
      {(onRetry || detail) && (
        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
          {onRetry && <Button small onClick={onRetry}>{t.probarOtraVez}</Button>}
          {detail && <Button small kind="text" onClick={() => { void navigator.clipboard.writeText(detail).then(() => setCopied(true)) }}>{copied ? t.copiado : t.copiarDetalle}</Button>}
        </div>
      )}
    </div>
  )
}
