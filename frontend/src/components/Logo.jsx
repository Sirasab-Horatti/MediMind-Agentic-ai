/**
 * MediMind - brand logo mark. A neural pulse inside a rounded square:
 * a heartbeat line merged with an AI node network.
 */

export default function Logo({ size = 34, radius = 10, title = 'MediMind logo' }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      role="img"
      aria-label={title}
      style={{ flex: 'none' }}
    >
      <defs>
        <linearGradient id="mm-logo-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#2f74e5" />
          <stop offset="100%" stopColor="#0e9bb5" />
        </linearGradient>
      </defs>
      <rect width="40" height="40" rx={radius} fill="url(#mm-logo-bg)" />
      {/* neural nodes */}
      <circle cx="12" cy="12" r="1.8" fill="rgba(255,255,255,0.55)" />
      <circle cx="28" cy="10" r="1.4" fill="rgba(255,255,255,0.4)" />
      <circle cx="31" cy="22" r="1.6" fill="rgba(255,255,255,0.45)" />
      <path d="M12 12 L20 14 M28 10 L20 14" stroke="rgba(255,255,255,0.3)" strokeWidth="1" />
      {/* pulse */}
      <path
        d="M7 24h6l2.5-7 4.5 12 2.5-7H31"
        fill="none"
        stroke="#fff"
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
