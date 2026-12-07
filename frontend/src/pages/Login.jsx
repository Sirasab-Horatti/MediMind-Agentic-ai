/**
 * MediMind - login page.
 *
 * Split-screen premium design:
 *   LEFT  - navy branding panel with abstract neural-pulse visual
 *   RIGHT - professional login card with security indicator
 */

import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext.jsx'
import Logo from '../components/Logo.jsx'
import {
  IconLock,
  IconPulse,
  IconShield,
  IconSparkles,
} from '../components/Icons.jsx'

/** Abstract AI/healthcare visual: neural nodes + pulse trace. */
function BrandVisual() {
  return (
    <svg
      viewBox="0 0 560 190"
      style={{ width: '100%', maxWidth: 560, display: 'block' }}
      role="img"
      aria-label="Abstract visualization of AI neural networks analyzing a heartbeat signal"
    >
      <defs>
        <linearGradient id="pulse-grad" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor="#2dd4bf" stopOpacity="0.1" />
          <stop offset="45%" stopColor="#2dd4bf" />
          <stop offset="70%" stopColor="#67b8f7" />
          <stop offset="100%" stopColor="#67b8f7" stopOpacity="0.15" />
        </linearGradient>
        <radialGradient id="node-glow" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0%" stopColor="#5eead4" stopOpacity="0.9" />
          <stop offset="100%" stopColor="#5eead4" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* pulse trace */}
      <path
        d="M10 95 H120 L145 95 L160 55 L182 135 L200 78 L215 95 H320 L345 95 L360 62 L380 122 L398 84 L412 95 H550"
        fill="none"
        stroke="url(#pulse-grad)"
        strokeWidth="2.4"
        strokeLinecap="round"
      />

      {/* neural nodes */}
      {[
        [120, 95], [160, 55], [182, 135], [320, 95], [360, 62], [380, 122],
      ].map(([x, y], i) => (
        <g key={i}>
          <circle cx={x} cy={y} r="16" fill="url(#node-glow)" opacity="0.35" />
          <circle cx={x} cy={y} r="4" fill="#5eead4" />
        </g>
      ))}

      {/* network links */}
      <g stroke="rgba(103,184,247,0.28)" strokeWidth="1">
        <path d="M160 55 L320 95 M182 135 L320 95 M160 55 L360 62 M182 135 L380 122 M320 95 L360 62 M320 95 L380 122" />
      </g>

      {/* scanning frame */}
      <rect x="300" y="20" width="150" height="150" rx="14" fill="none" stroke="rgba(94,234,212,0.25)" strokeDasharray="6 8" />
    </svg>
  )
}

const FEATURES = [
  { icon: IconPulse, text: 'AI Symptom Analysis' },
  { icon: IconSparkles, text: 'Machine Learning Assessment' },
  { icon: IconShield, text: 'Multi-Agent Intelligence' },
]

export default function Login() {
  const { login, loading, error, setError } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [localError, setLocalError] = useState(null)

  // Set by the centralized session handler when a session ends, and by
  // ProtectedRoute when an unauthenticated visitor asks for a page.
  const sessionEnded = location.state?.reason
  const returnTo = location.state?.from

  const handleSubmit = async (event) => {
    event.preventDefault()
    if (!email.trim() || !password) {
      setLocalError('Please enter your email and password.')
      return
    }
    setLocalError(null)
    setError?.(null)
    try {
      const user = await login(email.trim(), password)
      // Return to the page that asked for authentication, but only for a
      // same-app path (never an absolute/protocol-relative redirect).
      const safeReturn =
        typeof returnTo === 'string' &&
        returnTo.startsWith('/') &&
        !returnTo.startsWith('//') &&
        returnTo !== '/login'
      // Otherwise land each role on its own workspace
      const home = user?.role === 'ADMIN' ? '/admin' : user?.role === 'DOCTOR' ? '/doctor' : '/'
      navigate(safeReturn ? returnTo : home, { replace: true })
    } catch {
      /* error surfaced through the auth context */
    }
  }

  const shownError = localError || error

  return (
    <div className="auth-wrap">
      {/* LEFT: brand panel */}
      <section className="auth-brand-panel" aria-label="MediMind introduction">
        <div className="auth-brand-top">
          <Logo size={42} radius={12} />
          <div>
            <div className="auth-brand-name">MediMind</div>
            <div className="auth-brand-sub">Intelligent Healthcare Assistance, Powered by AI</div>
          </div>
        </div>

        <div className="auth-brand-middle">
          <span className="auth-brand-eyebrow">
            <IconSparkles size={13} />
            Agentic AI Healthcare Platform
          </span>
          <h1>
            Your Intelligent <span className="brand-highlight">Healthcare Companion</span>
          </h1>
          <p>
            AI-powered symptom analysis and preliminary health assessment — understanding
            what you feel through natural language, machine learning, and a transparent
            multi-agent workflow.
          </p>

          <div className="auth-visual">
            <BrandVisual />
          </div>

          <div className="auth-feature-list">
            {FEATURES.map(({ icon: Icon, text }) => (
              <div className="auth-feature" key={text}>
                <span className="feature-icon"><Icon size={16} /></span>
                {text}
              </div>
            ))}
          </div>
        </div>

        <div className="auth-brand-foot">
          <IconLock size={14} />
          Your health information stays private and encrypted in transit.
        </div>
      </section>

      {/* RIGHT: login card */}
      <section className="auth-form-panel" aria-label="Sign in">
        <div className="auth-card">
          <div className="auth-mobile-brand" style={{ marginBottom: 18 }}>
            <Logo size={36} radius={10} />
            <div>
              <div className="auth-brand-name" style={{ color: 'var(--text)' }}>MediMind</div>
            </div>
          </div>

          <h2>Welcome back</h2>
          <p className="auth-card-sub">Sign in to access your health assessments.</p>

          <form onSubmit={handleSubmit} noValidate>
            <label htmlFor="email">Email address</label>
            <input
              id="email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
            />

            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
            />

            <div className="flex-between" style={{ marginTop: 10 }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 7, margin: 0, fontWeight: 500, fontSize: 13 }}>
                <input type="checkbox" style={{ width: 'auto' }} /> Remember me
              </label>
              <a href="#forgot" className="small" onClick={(e) => e.preventDefault()}>
                Forgot password?
              </a>
            </div>

            {!shownError && sessionEnded && (
              <div className="alert alert-warning" role="status">
                {sessionEnded === 'expired'
                  ? 'Your session expired for your security. Please sign in again.'
                  : 'Your session is no longer valid. Please sign in again.'}
              </div>
            )}

            {shownError && (
              <div className="alert alert-danger" role="alert">{shownError}</div>
            )}

            <button className="btn btn-primary btn-lg btn-block mt-16" type="submit" disabled={loading}>
              {loading ? 'Signing in…' : 'Sign In'}
            </button>
          </form>

          <p className="auth-switch">
            New to MediMind? <Link to="/register">Create an account</Link>
          </p>

          <div className="auth-security">
            <IconShield size={14} />
            Your health information is protected with secure authentication.
          </div>
        </div>
      </section>
    </div>
  )
}
