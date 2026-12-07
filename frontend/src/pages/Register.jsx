/**
 * MediMind - registration page.
 *
 * Three-step onboarding wizard:
 *   Step 1: basic account information (name, email, password)
 *   Step 2: optional profile information (age, gender) - stored via the
 *           profile API after the account exists
 *   Step 3: confirmation + account creation (real authAPI.register call)
 */

import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext.jsx'
import Logo from '../components/Logo.jsx'
import { profileAPI } from '../services/api'
import {
  IconArrowLeft,
  IconArrowRight,
  IconCheck,
  IconLock,
  IconShield,
  IconSparkles,
  IconUser,
} from '../components/Icons.jsx'

const STEPS = ['Account', 'Profile', 'Confirm']

const FEATURE_LIST = [
  'AI symptom analysis with NLP',
  'Five-agent diagnosis workflow',
  'Downloadable health reports',
  'Private & secure by design',
]

export default function Register() {
  const { register, loading, error, setError } = useAuth()
  const navigate = useNavigate()

  const [step, setStep] = useState(0)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [age, setAge] = useState('')
  const [gender, setGender] = useState('')
  const [inviteCode, setInviteCode] = useState('')
  const [localError, setLocalError] = useState(null)

  const validateStep1 = () => {
    if (!name.trim() || name.trim().length < 2) return 'Please enter your full name.'
    if (!email.trim()) return 'Please enter your email.'
    if (password.length < 8) return 'Password must be at least 8 characters.'
    if (password !== confirm) return 'Passwords do not match.'
    return null
  }

  const handleNext = () => {
    if (step === 0) {
      const problem = validateStep1()
      if (problem) return setLocalError(problem)
    }
    if (step === 1 && age && (Number(age) < 1 || Number(age) > 120)) {
      return setLocalError('Please enter a valid age between 1 and 120.')
    }
    setLocalError(null)
    setStep((s) => Math.min(s + 1, 2))
  }

  const handleBack = () => {
    setLocalError(null)
    setError?.(null)
    setStep((s) => Math.max(s - 1, 0))
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    const problem = validateStep1()
    if (problem) {
      setLocalError(problem)
      setStep(0)
      return
    }
    setLocalError(null)
    try {
      const extra = {}
      if (inviteCode.trim()) {
        extra.requested_role = 'DOCTOR'
        extra.invite_code = inviteCode.trim()
      }
      const user = await register(name.trim(), email.trim(), password, extra)
      // Persist the optional profile info from step 2 (best-effort)
      if (age || gender) {
        try {
          await profileAPI.update({
            age: age ? Number(age) : undefined,
            gender: gender || undefined,
          })
        } catch {
          /* non-fatal: can be added later from the Profile page */
        }
      }
      // Land each role on its own workspace
      const home = user?.role === 'ADMIN' ? '/admin' : user?.role === 'DOCTOR' ? '/doctor' : '/'
      navigate(home, { replace: true })
    } catch {
      /* error surfaced through the auth context */
    }
  }

  const shownError = localError || error

  return (
    <div className="auth-wrap">
      {/* LEFT: brand panel */}
      <section className="auth-brand-panel" aria-label="About MediMind">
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
            Create your account
          </span>
          <h1>
            Begin your journey to <span className="brand-highlight">smarter health insights</span>
          </h1>
          <p>
            Join MediMind to describe symptoms in plain language and receive an AI-powered
            preliminary assessment — organized by a transparent multi-agent workflow.
          </p>

          <div className="auth-feature-list">
            {FEATURE_LIST.map((text) => (
              <div className="auth-feature" key={text}>
                <span className="feature-icon"><IconCheck size={15} /></span>
                {text}
              </div>
            ))}
          </div>
        </div>

        <div className="auth-brand-foot">
          <IconLock size={14} />
          Your data is stored securely and visible only to you.
        </div>
      </section>

      {/* RIGHT: wizard card */}
      <section className="auth-form-panel" aria-label="Create account">
        <div className="auth-card">
          <div className="auth-mobile-brand" style={{ marginBottom: 18 }}>
            <Logo size={36} radius={10} />
            <div>
              <div className="auth-brand-name" style={{ color: 'var(--text)' }}>MediMind</div>
            </div>
          </div>

          <h2>Create your account</h2>
          <p className="auth-card-sub">Step {step + 1} of 3 — {STEPS[step]}</p>

          {/* Progress indicator */}
          <div className="stepper" role="group" aria-label={`Registration step ${step + 1} of 3`}>
            {STEPS.map((label, index) => (
              <div key={label} style={{ display: 'contents' }}>
                {index > 0 && <div className={`stepper-bar${index <= step ? ' done' : ''}`} />}
                <div className={`stepper-step${index === step ? ' active' : index < step ? ' done' : ''}`}>
                  <span className="stepper-circle">
                    {index < step ? <IconCheck size={14} /> : index + 1}
                  </span>
                  <span className="stepper-label">{label}</span>
                </div>
              </div>
            ))}
          </div>

          <form onSubmit={handleSubmit} noValidate>
            <div key={step} className="page-enter">
            {/* STEP 1: account info */}
            {step === 0 && (
              <>
                <label htmlFor="name">Full name</label>
                <input
                  id="name"
                  type="text"
                  autoComplete="name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Your full name"
                />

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
                  autoComplete="new-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="At least 8 characters"
                />
                <p className="field-hint">Minimum 8 characters. Stored as a bcrypt hash — never in plaintext.</p>

                <label htmlFor="confirm">Confirm password</label>
                <input
                  id="confirm"
                  type="password"
                  autoComplete="new-password"
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  placeholder="Repeat your password"
                />

                <label htmlFor="invite">Healthcare professional invite code (optional)</label>
                <input
                  id="invite"
                  type="text"
                  value={inviteCode}
                  onChange={(e) => setInviteCode(e.target.value)}
                  placeholder="Only for verified doctors"
                />
                <p className="field-hint">
                  Patients can leave this empty. A valid doctor code from the MediMind team grants a
                  DOCTOR account; codes are verified server-side.
                </p>
              </>
            )}

            {/* STEP 2: optional profile info */}
            {step === 1 && (
              <>
                <div className="detected-panel">
                  <div className="detected-head">
                    <IconUser size={15} />
                    Optional — helps personalize your assessments
                  </div>
                  <p className="muted small" style={{ margin: 0 }}>
                    You can skip this step and add it later from your Profile page.
                  </p>
                </div>

                <label htmlFor="age">Age (optional)</label>
                <input
                  id="age"
                  type="number"
                  min="1"
                  max="120"
                  value={age}
                  onChange={(e) => setAge(e.target.value)}
                  placeholder="e.g. 28"
                />

                <label htmlFor="gender">Gender (optional)</label>
                <select id="gender" value={gender} onChange={(e) => setGender(e.target.value)}>
                  <option value="">Prefer not to say</option>
                  <option value="Male">Male</option>
                  <option value="Female">Female</option>
                  <option value="Other">Other</option>
                </select>
              </>
            )}

            {/* STEP 3: confirmation */}
            {step === 2 && (
              <>
                <div className="review-list">
                  <div className="review-row">
                    <span className="review-label">Full name</span>
                    <span className="review-value">{name.trim()}</span>
                  </div>
                  <div className="review-row">
                    <span className="review-label">Email</span>
                    <span className="review-value">{email.trim()}</span>
                  </div>
                  <div className="review-row">
                    <span className="review-label">Age</span>
                    <span className="review-value">{age ? `${age} years` : 'Not provided'}</span>
                  </div>
                  <div className="review-row">
                    <span className="review-label">Gender</span>
                    <span className="review-value">{gender || 'Prefer not to say'}</span>
                  </div>
                  {inviteCode.trim() && (
                    <div className="review-row">
                      <span className="review-label">Account type</span>
                      <span className="review-value">Healthcare professional (code provided)</span>
                    </div>
                  )}
                </div>
                <p className="field-hint">
                  By registering you acknowledge MediMind is an educational decision-support tool,
                  not a medical device.
                </p>
              </>
            )}

            </div>

            {shownError && (
              <div className="alert alert-danger" role="alert">{shownError}</div>
            )}

            {/* Wizard controls */}
            <div className="flex-between mt-16">
              {step > 0 ? (
                <button type="button" className="btn btn-secondary" onClick={handleBack}>
                  <IconArrowLeft size={16} />
                  Back
                </button>
              ) : <span />}

              {step < 2 ? (
                <button type="button" className="btn btn-primary" onClick={handleNext}>
                  Continue
                  <IconArrowRight size={16} />
                </button>
              ) : (
                <button type="submit" className="btn btn-primary" disabled={loading}>
                  {loading ? 'Creating account…' : 'Create Account'}
                </button>
              )}
            </div>
          </form>

          <p className="auth-switch">
            Already have an account? <Link to="/login">Sign in</Link>
          </p>

          <div className="auth-security">
            <IconShield size={14} />
            Protected by JWT authentication & bcrypt hashing.
          </div>
        </div>
      </section>
    </div>
  )
}
