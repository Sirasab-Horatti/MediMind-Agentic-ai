/**
 * MediMind - circular confidence gauge.
 *
 * Renders the REAL model confidence passed by the caller. Nothing is
 * invented here: value is expected in [0, 1]. The arc animates from 0 to
 * the target on mount via a CSS transition on stroke-dashoffset.
 */

import { useEffect, useState } from 'react'

export default function ConfidenceDonut({ value, size = 158, stroke = 12, light = false, caption = 'Confidence' }) {
  const [shown, setShown] = useState(0)
  const pct = Math.max(0, Math.min(1, value ?? 0))

  useEffect(() => {
    const t = setTimeout(() => setShown(pct), 80)
    return () => clearTimeout(t)
  }, [pct])

  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  const gradientId = light ? 'donutGradLight' : 'donutGradDark'

  return (
    <div className={`donut${light ? ' donut-light' : ''}`} style={{ width: size, height: size }}>
      <svg viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#2dd4bf" />
            <stop offset="100%" stopColor="#2f74e5" />
          </linearGradient>
        </defs>
        <circle className="donut-track" cx={size / 2} cy={size / 2} r={r} strokeWidth={stroke} />
        <circle
          className="donut-value"
          cx={size / 2}
          cy={size / 2}
          r={r}
          strokeWidth={stroke}
          stroke={`url(#${gradientId})`}
          strokeDasharray={c}
          strokeDashoffset={c * (1 - shown)}
        />
      </svg>
      <div className="donut-center" role="status" aria-label={`Confidence ${(pct * 100).toFixed(1)} percent`}>
        <span className="donut-num">{(pct * 100).toFixed(1)}%</span>
        <span className="donut-cap">{caption}</span>
      </div>
    </div>
  )
}
