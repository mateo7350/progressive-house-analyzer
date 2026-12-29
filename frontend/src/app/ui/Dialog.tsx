import { useEffect, useRef, type ReactNode } from 'react'
import { usePresence } from 'motion/react'
import { useTiming } from '../useTiming'

/** The app's modal window. Escape and a click outside close it, unless it is `locked` while something is under way. */
export function Dialog({ label, locked = false, className, onClose, children }: { label: string; locked?: boolean; className?: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [present, gone] = usePresence()
  const { base } = useTiming()
  useEffect(() => {
    const dialog = ref.current
    if (present) {
      if (!dialog?.open) dialog?.showModal()
      return
    }
    dialog?.close() // the closing movement is motion.css's; the element stays until it is over
    const timer = window.setTimeout(() => gone?.(), base.duration * 1000)
    return () => window.clearTimeout(timer)
  }, [present, gone, base.duration])
  useEffect(() => {
    const dialog = ref.current
    return () => dialog?.close()
  }, [])
  const close = (): void => { if (!locked) onClose() }
  return (
    <dialog ref={ref} className={className ? `pha-dialog ${className}` : 'pha-dialog'} aria-label={label} onCancel={(e) => { e.preventDefault(); close() }} onClick={(e) => { if (e.target === e.currentTarget) close() }}>
      <div className="pha-dialog-body">{children}</div>
    </dialog>
  )
}
