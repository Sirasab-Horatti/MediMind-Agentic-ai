/**
 * MediMind - minimal professional footer with Privacy / About /
 * Disclaimer links (accessible modal dialogs).
 */

import { useEffect, useState } from 'react'
import Logo from './Logo.jsx'

const CONTENT = {
  privacy: {
    title: 'Privacy',
    body: [
      'MediMind stores only the information required for the assessment workflow: your account details, the symptoms you describe, the resulting predictions, and the reports you generate.',
      'All records are tied to your user account. Symptom records, predictions and reports are visible only to you, and access is enforced by the backend on every request.',
      'Passwords are stored as bcrypt hashes and sessions use signed JWT tokens. MediMind does not share your data with third parties and involves no external AI service.',
    ],
  },
  about: {
    title: 'About',
    body: [
      'MediMind is an agentic AI-based intelligent healthcare decision-support system. It combines natural language processing, a trained machine-learning classifier, and a five-agent reasoning workflow to produce a preliminary health assessment.',
      'The platform is built for education and demonstration: every prediction is probabilistic, the model metrics are measured on a held-out test set, and the full agent workflow is visible for every assessment.',
      'MediMind is not a medical device and does not provide diagnoses or prescriptions.',
    ],
  },
  disclaimer: {
    title: 'Medical Disclaimer',
    body: [
      'MediMind provides an AI-based preliminary health assessment for educational and decision-support purposes only.',
      'It is not a substitute for professional medical diagnosis, treatment, or emergency care. Model output is probabilistic and should not be treated as a definitive diagnosis.',
      'If you are experiencing a medical emergency, contact your local emergency number immediately.',
    ],
  },
}

export default function Footer() {
  const [open, setOpen] = useState(null) // 'privacy' | 'about' | 'disclaimer' | null
  const active = open ? CONTENT[open] : null

  // The topbar help icon opens the About dialog (decoupled via event)
  useEffect(() => {
    const handle = () => setOpen('about')
    window.addEventListener('medimind:about', handle)
    return () => window.removeEventListener('medimind:about', handle)
  }, [])

  return (
    <footer className="app-footer">
      <div className="footer-inner">
        <div className="footer-brand">
          <Logo size={30} radius={9} />
          <div>
            <div className="fb-name">MediMind</div>
            <div className="fb-sub">AI Healthcare Decision Support</div>
          </div>
        </div>
        <nav className="footer-links" aria-label="Footer">
          <a
            href="#privacy"
            onClick={(e) => { e.preventDefault(); setOpen('privacy') }}
          >
            Privacy
          </a>
          <a
            href="#about"
            onClick={(e) => { e.preventDefault(); setOpen('about') }}
          >
            About
          </a>
          <a
            href="#disclaimer"
            onClick={(e) => { e.preventDefault(); setOpen('disclaimer') }}
          >
            Disclaimer
          </a>
        </nav>
      </div>
      <p className="footer-note">
        AI-generated information should not replace professional medical advice.
      </p>

      {active && (
        <div
          className="processing-overlay"
          role="dialog"
          aria-modal="true"
          aria-label={active.title}
          onClick={() => setOpen(null)}
        >
          <div
            className="processing-card"
            style={{ maxWidth: 520 }}
            onClick={(e) => e.stopPropagation()}
          >
            <h3 style={{ fontSize: 19 }}>{active.title}</h3>
            {active.body.map((paragraph) => (
              <p key={paragraph.slice(0, 24)} style={{ color: 'var(--text-soft)', fontSize: 14, lineHeight: 1.65 }}>
                {paragraph}
              </p>
            ))}
            <div style={{ textAlign: 'right', marginTop: 14 }}>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setOpen(null)}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </footer>
  )
}
