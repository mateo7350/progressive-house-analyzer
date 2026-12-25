import type { SelectHTMLAttributes } from 'react'

/** The app's drop-down. The browser keeps the keyboard and the screen-reader behaviour; the list is drawn like the rest. */
export function Select({ className, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={className ? `pha-select ${className}` : 'pha-select'} {...props} />
}
