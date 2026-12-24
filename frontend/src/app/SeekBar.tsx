import type { CSSProperties, InputHTMLAttributes } from 'react'

/** The playback bar of an audio player. The browser's own one picks a dark rail for a light accent, so it is drawn here. */
export default function SeekBar({ value, max, ...rest }: Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'value' | 'max' | 'style' | 'className'> & { value: number; max: number }) {
  return <input type="range" className="pha-seek" min={0} max={max} value={value} style={{ '--pha-fill': `${(value / max) * 100}%` } as CSSProperties} {...rest} />
}
