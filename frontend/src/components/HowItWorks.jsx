/**
 * MediMind - "How MediMind Works" transparency section.
 *
 * Explains the real six-step pipeline. Used on the dashboard and the
 * symptom assessment page so the architecture is visible in demos.
 */

import {
  IconBot,
  IconBrain,
  IconFileText,
  IconLayers,
  IconPulse,
  IconUser,
} from './Icons.jsx'

const STEPS = [
  { icon: IconUser, title: 'You describe your symptoms', text: 'In natural language, at your own pace.' },
  { icon: IconPulse, title: 'NLP identifies symptoms', text: 'Aliases, negation, duration and severity are detected.' },
  { icon: IconLayers, title: 'Preprocessing prepares data', text: 'Symptoms become model-ready feature vectors.' },
  { icon: IconBrain, title: 'Diagnosis agent runs the model', text: 'A trained ML classifier estimates condition probabilities.' },
  { icon: IconBot, title: 'Recommendation agent guides', text: 'General care and safety guidance — never prescriptions.' },
  { icon: IconFileText, title: 'Your report is created', text: 'Everything is saved with a downloadable PDF.' },
]

export default function HowItWorks() {
  return (
    <section className="card" aria-label="How MediMind works">
      <span className="section-eyebrow">AI Transparency</span>
      <h2 style={{ marginTop: 6 }}>How MediMind Works</h2>
      <p className="card-sub">
        Every assessment passes through the same transparent pipeline — no black boxes.
      </p>
      <div className="how-grid">
        {STEPS.map(({ icon: Icon, title, text }, index) => (
          <div key={title} className="how-step">
            <span className="how-num">{index + 1}</span>
            <div>
              <h4>
                <Icon size={13} style={{ marginRight: 6, verticalAlign: '-2px' }} />
                {title}
              </h4>
              <p>{text}</p>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
