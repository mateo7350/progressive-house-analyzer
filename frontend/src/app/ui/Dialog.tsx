import { useEffect, useRef, type ReactNode } from 'react'

/** The app's modal window. Escape and a click outside close it, unless it is `locked` while something is under way. */
export function Dialog({ label, locked = false, onClose, children }: { label: string; locked?: boolean; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  const close = (): void => { if (!locked) onClose() }
  return (
    <dialog ref={ref} className="pha-dialog" aria-label={label} onCancel={(e) => { e.preventDefault(); close() }} onClick={(e) => { if (e.target === e.currentTarget) close() }}>
      <div className="pha-dialog-body">{children}</div>
    </dialog>
  )
}
