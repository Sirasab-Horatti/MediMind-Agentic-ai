/**
 * MediMind - agent pipeline visualization.
 *
 * Renders the executed agents as a connected node graph and animates
 * them sequentially once `runKey` changes. Only agents actually
 * reported by the backend in `executed_agents` are shown — nothing is
 * fabricated. Each node carries the agent's responsibility and a live
 * status; the graph is framed by "User Input" and "Assessment"
 * terminals so the agentic flow reads end-to-end.
 */

import { useEffect, useState } from 'react'
import {
  IconBot,
  IconBrain,
  IconCheck,
  IconLayers,
  IconPulse,
  IconStickyNote,
  IconUser,
} from './Icons.jsx'

const AGENT_META = {
  interaction_agent: {
    label: 'Interaction Agent',
    tag: 'Agent 1',
    sub: 'Understands the user request',
    icon: IconUser,
  },
  symptom_agent: {
    label: 'Symptom Analysis Agent',
    tag: 'Agent 2',
    sub: 'Extracts relevant symptoms',
    icon: IconPulse,
  },
  preprocessing_agent: {
    label: 'Preprocessing Agent',
    tag: 'Agent 3',
    sub: 'Prepares model features',
    icon: IconLayers,
  },
  diagnosis_agent: {
    label: 'Diagnosis Agent',
    tag: 'Agent 4',
    sub: 'Runs the ML prediction',
    icon: IconBrain,
  },
  recommendation_agent: {
    label: 'Recommendation Agent',
    tag: 'Agent 5',
    sub: 'Generates general guidance',
    icon: IconStickyNote,
  },
}

export default function AgentPipeline({ agents = [], runKey = 0, vertical = false }) {
  const [visibleCount, setVisibleCount] = useState(0)

  useEffect(() => {
    setVisibleCount(0)
    if (agents.length === 0) return
    const timers = []
    agents.forEach((_, index) => {
      timers.push(setTimeout(() => setVisibleCount(index + 1), 300 + index * 420))
    })
    return () => timers.forEach(clearTimeout)
  }, [runKey, agents])

  if (agents.length === 0) return null

  const renderTerminal = (key, label, done) => (
    <div key={key} className="pipeline-node pipeline-terminal">
      <div className="node-box" style={done ? { borderColor: 'var(--teal-500)', color: 'var(--teal-600)' } : undefined}>
        {label === 'User Input' ? <IconUser size={22} /> : <IconCheck size={22} />}
      </div>
      <div>
        <div className="node-tag">{label === 'User Input' ? 'Start' : 'Output'}</div>
        <div className="node-label" style={{ fontWeight: 700 }}>{label}</div>
      </div>
    </div>
  )

  return (
    <div className={`pipeline${vertical ? ' pipeline-vertical' : ''}`} aria-label="AI agent workflow">
      {renderTerminal('terminal-start', 'User Input', true)}

      {agents.map((agent, index) => {
        const meta = AGENT_META[agent] || { label: agent, tag: `Agent ${index + 1}`, sub: '', icon: IconBot }
        const Icon = meta.icon
        const done = index < visibleCount
        const running = index === visibleCount
        const linkDone = index > 0 && index <= visibleCount - 1
        return (
          <div key={agent} style={{ display: 'contents' }}>
            <div className={`pipeline-link${linkDone ? ' done' : ''}${running ? ' active' : ''}`}>
              <span className="link-pulse" />
            </div>
            <div className={`pipeline-node${done ? ' done' : ''}`}>
              <div className="node-box">
                <Icon size={24} />
                {done && (
                  <span className="node-check">
                    <IconCheck size={10} />
                  </span>
                )}
              </div>
              <div>
                <div className="node-tag">{meta.tag}</div>
                <div className="node-label">{meta.label}</div>
                {meta.sub && <div className="node-sub">{meta.sub}</div>}
                <div className="node-status">
                  {done ? (
                    <><IconCheck size={10} /> Complete</>
                  ) : running ? (
                    <>Running…</>
                  ) : (
                    <>Queued</>
                  )}
                </div>
              </div>
            </div>
          </div>
        )
      })}

      <div className={`pipeline-link${visibleCount >= agents.length ? ' done' : ''}`}>
        <span className="link-pulse" />
      </div>
      {renderTerminal('terminal-end', 'Assessment', visibleCount >= agents.length)}
    </div>
  )
}
