/**
 * MediMind - full-screen AI processing overlay.
 *
 * Shown while the multi-agent assessment runs. The step list mirrors the
 * five pipeline stages; steps tick off sequentially while the real
 * backend request is in flight, giving visible "system activity"
 * feedback instead of a bare spinner.
 */

import { useEffect, useState } from 'react'
import { IconBot, IconLayers, IconPulse, IconStickyNote, IconUser } from './Icons.jsx'

const STEPS = [
  { key: 'understand', label: 'Understanding symptoms', icon: IconUser },
  { key: 'nlp', label: 'Processing natural language', icon: IconPulse },
  { key: 'features', label: 'Preparing medical features', icon: IconLayers },
  { key: 'predict', label: 'Running prediction model', icon: IconBot },
  { key: 'recommend', label: 'Generating recommendations', icon: IconStickyNote },
]

const STEP_MS = 620

export default function ProcessingOverlay({ active, title = 'Analyzing your health information' }) {
  const [current, setCurrent] = useState(0)

  useEffect(() => {
    if (!active) {
      setCurrent(0)
      return undefined
    }
    const timer = setInterval(() => {
      setCurrent((c) => (c < STEPS.length - 1 ? c + 1 : c))
    }, STEP_MS)
    return () => clearInterval(timer)
  }, [active])

  if (!active) return null

  return (
    <div className="processing-overlay" role="alert" aria-live="assertive">
      <div className="processing-card">
        <div className="processing-head">
          <div className="scan-ring" aria-hidden="true">
            <span className="ring" />
            <span className="ring-inner" />
            <span className="ring-core">
              <IconBot size={22} />
            </span>
          </div>
          <h3>{title}</h3>
          <p>MediMind&apos;s multi-agent workflow is processing your assessment</p>
        </div>

        <div className="agent-checklist">
          {STEPS.map((step, index) => {
            const Icon = step.icon
            const state = index < current ? 'done' : index === current ? 'running' : 'pending'
            return (
              <div key={step.key} className={`agent-check-row ${state}`}>
                <span className="check-icon">
                  {state === 'done' ? '✓' : <Icon size={12} />}
                </span>
                <span>{step.label}</span>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
