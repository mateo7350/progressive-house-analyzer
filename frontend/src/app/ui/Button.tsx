import type { ButtonHTMLAttributes, Ref } from 'react'

type ButtonKind = 'primary' | 'secondary' | 'text'

/** Every action button of the app: one filled one for the main action, the rest with a border or as plain text.
 *  Its looks (hover, pressed, off) are in motion.css; `style` is for where it sits, not for how it looks. */
export function Button({ kind = 'secondary', small, className, type = 'button', ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: ButtonKind; small?: boolean; ref?: Ref<HTMLButtonElement> }) {
  return <button type={type} className={['pha-btn', `pha-btn-${kind}`, small && 'pha-btn-small', className].filter(Boolean).join(' ')} {...rest} />
}
