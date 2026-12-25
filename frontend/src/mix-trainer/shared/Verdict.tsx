import type { ReactNode } from 'react'
import { Check, X } from 'lucide-react'

/** Right or wrong, said with an icon and words: the interface has no colour for it. */
export default function Verdict({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <span data-verdict={ok ? 'ok' : 'wrong'} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
      {ok ? <Check size={14} aria-hidden /> : <X size={14} aria-hidden />}
      {children}
    </span>
  )
}
