/**
 * MediMind 4.0 - AI Transparency Center (/transparency).
 *
 * A single, honest source of truth about how MediMind works: the agent
 * pipeline, the ML model, NLP processing, limitations, privacy, and the
 * role of human review. Every claim mirrors what the system actually does.
 */

import HowItWorks from '../components/HowItWorks.jsx'
import { IconBot, IconBrain, IconCpu, IconEye, IconFileText, IconLock, IconMic, IconPulse, IconShield } from '../components/Icons.jsx'

const AGENTS = [
  {
    icon: IconBot,
    name: 'Interaction Agent',
    role: 'Understands your request',
    detail:
      'Classifies your intent (assessment, question, greeting), checks message quality, and asks for clarification when your description is too vague to analyze safely.',
  },
  {
    icon: IconPulse,
    name: 'Symptom Analysis Agent',
    role: 'Extracts what you reported',
    detail:
      'Runs NLP over your words: matches phrases to the known symptom vocabulary (including aliases and colloquial terms), detects negations ("no fever"), and extracts duration and severity.',
  },
  {
    icon: IconCpu,
    name: 'Preprocessing Agent',
    role: 'Prepares model input',
    detail:
      'Converts the extracted symptoms into the exact feature representation the ML model was trained on (TF-IDF symptom text), and reports unknown fragments instead of guessing.',
  },
  {
    icon: IconBrain,
    name: 'Diagnosis Agent',
    role: 'Runs the trained model',
    detail:
      'Feeds the prepared input to the deployed machine-learning model and returns its real output: the predicted condition, probability-based confidence, and the closest alternatives. It never alters or embellishes model output.',
  },
  {
    icon: IconShield,
    name: 'Recommendation Agent',
    role: 'Adds safe guidance',
    detail:
      'Attaches general, non-prescriptive precautions from the dataset, scales guidance by reported severity, and flags emergency red-flag symptoms that require urgent professional care.',
  },
]

const SECTIONS = [
  {
    icon: IconEye,
    title: 'How predictions are made',
    body: (
      <>
        <p>
          MediMind combines <strong>NLP</strong> (rule-based symptom extraction over a dataset-derived
          vocabulary of ~192 symptoms) with a <strong>supervised classifier</strong> trained on 20,000
          symptom-disease records covering 66 conditions. Your description is converted to structured
          symptoms, encoded the same way the training data was, and classified.
        </p>
        <p>
          The confidence percentage is the model&apos;s probability for its top class on that input.
          Because symptoms overlap across conditions, lower confidences are common and expected — the
          alternatives list shows which other conditions scored highest.
        </p>
      </>
    ),
  },
  {
    icon: IconLock,
    title: 'Data privacy',
    body: (
      <p>
        Accounts are protected with bcrypt password hashing and JWT sessions. Your assessments,
        reports and profile are visible only to you — plus doctors explicitly authorized for your
        record and platform administrators performing their duties. Every such access is written to
        a tamper-evident audit trail that never stores passwords or tokens.
      </p>
    ),
  },
  {
    icon: IconMic,
    title: 'Voice & multilingual processing',
    body: (
      <>
        <p>
          Voice input converts your speech into text in your browser (Web Speech API); the audio is
          then discarded unless you explicitly enable “Save voice messages” in Voice Settings. When
          saved, audio is stored privately and playable only by you — administrators never receive
          patient audio or transcripts.
        </p>
        <p>
          Non-English input (typed or spoken) is mapped to canonical English symptoms using local,
          offline phrase dictionaries before the standard NLP and agent pipeline runs — the same
          model assesses English and native-language descriptions alike. MediMind supports 11
          languages, works fully offline for translation, and never fabricates recognition results:
          if speech can’t be understood, it says so and offers text input instead.
        </p>
      </>
    ),
  },
  {
    icon: IconShield,
    title: 'Human review',
    body: (
      <p>
        Doctors using MediMind review AI output as a <em>second opinion</em>: they can mark
        assessments as reviewed, flag them for follow-up, and add professional notes. The AI
        prediction itself is read-only to everyone — including doctors. Doctor notes are always
        stored and displayed separately from AI-generated content.
      </p>
    ),
  },
  {
    icon: IconFileText,
    title: 'Auditability',
    body: (
      <p>
        Logins, role changes, doctor access to patient charts, note creation, report generation and
        feedback are all recorded in an audit log with timestamp, actor and IP. Logs never contain
        passwords, tokens or other secrets, and are reviewable only by administrators.
      </p>
    ),
  },
]

export default function Transparency() {
  return (
    <>
      <section className="hero" style={{ minHeight: 'auto', padding: '28px 32px' }}>
        <span className="hero-badge"><IconEye size={14} /> Transparency Center</span>
        <h1>MediMind AI Transparency Center</h1>
        <p className="hero-sub">
          Exactly how the system works, what it can and cannot do, and where humans stay in the loop.
        </p>
      </section>

      <div className="alert alert-warning">
        <strong>MediMind provides preliminary decision support — not a medical diagnosis.</strong>{' '}
        It does not replace qualified healthcare professionals, clinical examination, or laboratory
        testing. Never use it in an emergency: contact your local emergency service instead.
        MediMind AI features may occasionally be unavailable — structured assessment and
        report-analysis features may remain available independently.
      </div>

      {/* Agent pipeline */}
      <div className="card mt-24">
        <div className="card-head">
          <div>
            <h2>The 5-Agent Workflow</h2>
            <p className="card-sub mb-0">
              Each assessment flows through five specialized agents in a fixed sequence — the same
              pipeline for text, structured form input, and the AI assistant.
            </p>
          </div>
        </div>
        <div className="pipeline-vertical" style={{ gap: 14 }}>
          {AGENTS.map(({ icon: Icon, name, role, detail }, i) => (
            <div key={name} className="how-step" style={{ display: 'flex', gap: 14 }}>
              <span className="stage-num">{i + 1}</span>
              <div>
                <div className="flex-between">
                  <strong>{name}</strong>
                  <span className="badge badge-teal">{role}</span>
                </div>
                <p className="small muted" style={{ margin: '4px 0 0' }}>{detail}</p>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Deep dives */}
      <div className="grid-2 mt-24">
        {SECTIONS.map(({ icon: Icon, title, body }) => (
          <div className="card" key={title}>
            <div className="section-card-head" style={{ marginBottom: 8 }}>
              <span className="section-icon"><Icon size={18} /></span>
              <div>
                <h3>{title}</h3>
              </div>
            </div>
            {body}
          </div>
        ))}
      </div>

      {/* Limitations */}
      <div className="card mt-24">
        <div className="card-head">
          <div>
            <h2>Prediction Limitations</h2>
            <p className="card-sub mb-0">What this system genuinely cannot do — stated plainly.</p>
          </div>
        </div>
        <ul style={{ margin: 0, paddingLeft: 20, lineHeight: 1.9 }}>
          <li>It classifies symptom text; it cannot run tests, examine you, or see your history beyond what you enter here.</li>
          <li>Confidence is a probability over 66 known conditions — it is not a certainty and not a diagnosis.</li>
          <li>Symptoms you do not mention (or the NLP fails to detect) simply do not influence the result.</li>
          <li>Negation detection is rule-based and can occasionally misread informal phrasing — always check the “AI detected symptoms” list.</li>
          <li>Monitoring observations are patient-entered values; the system never invents device or IoT data.</li>
          <li>Doctor review, not AI output, is the only clinically meaningful interpretation of an assessment.</li>
        </ul>
      </div>

      {/* MediMind 6.5 - AI availability & reliability */}
      <div className="card mt-24">
        <div className="card-head">
          <div>
            <h2>AI Availability &amp; Reliability</h2>
            <p className="card-sub mb-0">
              MediMind is built from multiple independent processing layers - a temporary
              failure of one never takes down the whole platform.
            </p>
          </div>
        </div>
        <ul style={{ margin: 0, paddingLeft: 20, lineHeight: 1.9 }}>
          <li>MediMind uses multiple processing layers: the assistant, the NLP symptom extractor, the ML assessment model, the specialized report analyzers and the evidence library operate independently.</li>
          <li>Many features keep working even if the conversational AI is unavailable: login, symptom extraction, ML prediction, cardiac report analysis, report upload, monitoring, alerts, timeline, PDF reports and both dashboards.</li>
          <li>When an external AI provider is configured but temporarily fails, MediMind automatically falls back to the deterministic structured assistant and recovers to the primary provider on its own - no restart needed.</li>
          <li>Every AI response is labelled with its source: AI Assistant, Structured MediMind Assistant, Cardiac Report Analyzer, Evidence-Based Explanation, ML Assessment or Doctor Review.</li>
          <li>Fallback responses only use your authorized data and cited medical evidence - they never invent diagnoses, medications or unsupported advice.</li>
          <li>AI responses are not medical diagnoses. The availability indicator in the sidebar reflects the current assistant status honestly - it is never faked.</li>
        </ul>
      </div>

      <div className="mt-24">
        <HowItWorks />
      </div>
    </>
  )
}
