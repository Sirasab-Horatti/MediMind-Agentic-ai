/**
 * MediMind 8.0 - Patient Health Graph (§41, optional visualization).
 *
 * Renders one parameter's real measurement history as a simple inline SVG
 * line chart. Displayed ONLY when at least two real observations exist -
 * never fabricated, never interpolated. Values keep their original units.
 */

export function TrendGraph({ points, unit, parameterName }) {
  const real = (points || [])
    .filter((p) => p.value != null)
    .sort((a, b) => new Date(a.observed_at) - new Date(b.observed_at))

  if (real.length < 2) {
    return null  // §41: only display graphs when enough real observations exist
  }

  const width = 460
  const height = 140
  const padding = { top: 14, right: 16, bottom: 26, left: 42 }
  const innerW = width - padding.left - padding.right
  const innerH = height - padding.top - padding.bottom

  const values = real.map((p) => p.value)
  const minV = Math.min(...values)
  const maxV = Math.max(...values)
  const span = maxV - minV || 1
  const minT = new Date(real[0].observed_at).getTime()
  const maxT = new Date(real[real.length - 1].observed_at).getTime()
  const tSpan = maxT - minT || 1

  const x = (t) => padding.left + ((t - minT) / tSpan) * innerW
  const y = (v) => padding.top + (1 - (v - minV) / span) * innerH

  const path = real
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${x(new Date(p.observed_at).getTime()).toFixed(1)},${y(p.value).toFixed(1)}`)
    .join(' ')

  return (
    <div className="trend-graph">
      <div className="small" style={{ fontWeight: 600, marginBottom: 4 }}>
        {parameterName || real[0].parameter || 'Parameter'} ({unit || real[0].unit || ''})
      </div>
      <svg width="100%" viewBox={`0 0 ${width} ${height}`} role="img"
           aria-label={`${parameterName || 'parameter'} trend with ${real.length} observations`}>
        <line x1={padding.left} y1={height - padding.bottom} x2={width - padding.right}
              y2={height - padding.bottom} stroke="#e2e8f0" />
        <line x1={padding.left} y1={padding.top} x2={padding.left}
              y2={height - padding.bottom} stroke="#e2e8f0" />
        <text x={4} y={padding.top + 4} fontSize="10" fill="#64748b">{maxV}</text>
        <text x={4} y={height - padding.bottom} fontSize="10" fill="#64748b">{minV}</text>
        <path d={path} fill="none" stroke="#0d9488" strokeWidth="2" />
        {real.map((p, i) => (
          <circle key={i} cx={x(new Date(p.observed_at).getTime())} cy={y(p.value)}
                  r="3" fill="#0d9488">
            <title>{`${p.value} ${p.unit || ''} · ${new Date(p.observed_at).toLocaleDateString()}`}</title>
          </circle>
        ))}
        <text x={padding.left} y={height - 8} fontSize="10" fill="#64748b">
          {new Date(minT).toLocaleDateString()}
        </text>
        <text x={width - padding.right} y={height - 8} fontSize="10" fill="#64748b" textAnchor="end">
          {new Date(maxT).toLocaleDateString()}
        </text>
      </svg>
      <div className="small muted">
        {real.length} real observations · shown as recorded — clinical
        interpretation belongs to your doctor.
      </div>
    </div>
  )
}
