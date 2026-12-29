import type { ReactNode } from 'react'
import { Check, X } from '../../app/ui/icons'

/** Right or wrong, said with an icon and words: the interface has no colour for it. */
export default function Verdict({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <span data-verdict={ok ? 'ok' : 'wrong'} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
      {ok ? <Check aria-hidden /> : <X aria-hidden />}
      {children}
    </span>
  )
}
