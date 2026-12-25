import type { InputHTMLAttributes } from 'react'

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'className'>

export function Checkbox(props: Props) {
  return <input type="checkbox" className="pha-check" {...props} />
}

export function Radio(props: Props) {
  return <input type="radio" className="pha-radio" {...props} />
}
