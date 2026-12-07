/**
 * MediMind 5.0 - Admin Voice Analytics (/admin/voice-analytics).
 *
 * Aggregate, privacy-safe voice adoption metrics:
 *   - total voice interactions (stored voice messages)
 *   - stored-audio count (opt-in consent rate)
 *   - language usage breakdown
 *
 * No raw audio, no transcripts, no per-user rows: admins see adoption,
 * never patient speech content.
 */

import { useEffect, useState } from 'react'
import { voiceAPI, getErrorMessage } from '../services/api'
import { useVoice } from '../context/VoiceContext.jsx'
import { EmptyState, ErrorState, LoadingState } from '../components/States.jsx'
import {
  IconActivity,
  IconDatabase,
  IconGlobe,
  IconMic,
} from '../components/Icons.jsx'

const LANGUAGE_NAMES = {
  en: 'English', hi: 'Hindi', kn: 'Kannada', te: 'Telugu', ta: 'Tamil',
  ml: 'Malayalam', mr: 'Marathi', bn: 'Bengali', gu: 'Gujarati',
  pa: 'Punjabi', ur: 'Urdu',
}

export default function AdminVoiceAnalytics() {
  const { language } = useVoice()
  const [data, setData] = useState(null)
  const [days, setDays] = useState(30)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    setLoading(true)
    setError(null)
    voiceAPI
      .adminVoiceAnalytics(days)
      .then(setData)
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setLoading(false))
  }, [days])

  const maxLang = data?.language_usage
    ? Math.max(...Object.values(data.language_usage), 1)
    : 1

  return (
    <>
      <p className="page-intro">
        Aggregate voice-feature adoption across the platform. Raw audio and transcripts are never
        shown here — patient speech content stays private.
      </p>

      <div className="card" style={{ padding: 20, marginBottom: 18 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <span className="section-icon"><IconActivity size={18} /></span>
          <h3 style={{ fontSize: 17, margin: 0, flex: 1 }}>Voice adoption</h3>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} style={{ width: 'auto' }} aria-label="Period">
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
            <option value={365}>Last 365 days</option>
          </select>
        </div>
      </div>

      {loading && <LoadingState label="Loading voice analytics…" />}

      {error && (
        <div className="card">
          <ErrorState title="Could not load voice analytics" text={error} onRetry={() => setDays((d) => d)} />
        </div>
      )}

      {!loading && !error && data && (
        <>
          <div className="stats-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 14, marginBottom: 18 }}>
            <div className="card" style={{ padding: 18 }}>
              <div className="small muted">Voice interactions</div>
              <div style={{ fontSize: 30, fontWeight: 750 }}>{data.total_voice_messages}</div>
              <div className="small muted">stored voice messages ({data.period_days}d)</div>
            </div>
            <div className="card" style={{ padding: 18 }}>
              <div className="small muted">With saved audio</div>
              <div style={{ fontSize: 30, fontWeight: 750 }}>{data.stored_audio_messages}</div>
              <div className="small muted">opt-in consent only</div>
            </div>
            <div className="card" style={{ padding: 18 }}>
              <div className="small muted">Audio consent rate</div>
              <div style={{ fontSize: 30, fontWeight: 750 }}>
                {data.total_voice_messages
                  ? `${Math.round((data.stored_audio_messages / data.total_voice_messages) * 100)}%`
                  : '—'}
              </div>
              <div className="small muted">of stored messages keep audio</div>
            </div>
          </div>

          <div className="card" style={{ padding: 20 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
              <span className="section-icon"><IconGlobe size={17} /></span>
              <h4 style={{ margin: 0, fontSize: 16 }}>Language usage</h4>
            </div>
            {Object.keys(data.language_usage).length === 0 ? (
              <EmptyState
                icon={() => null}
                title="No voice data yet"
                text="Once patients start using voice features, aggregate language usage will appear here. No numbers are invented."
              />
            ) : (
              <div style={{ display: 'grid', gap: 10 }}>
                {Object.entries(data.language_usage).map(([code, count]) => (
                  <div key={code} style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <span style={{ width: 110, fontWeight: 650 }}>{LANGUAGE_NAMES[code] || code}</span>
                    <div
                      style={{
                        flex: 1, height: 10, borderRadius: 6,
                        background: 'var(--grad-primary)',
                        width: `${(count / maxLang) * 100}%`,
                        minWidth: count > 0 ? 8 : 0,
                      }}
                    />
                    <span className="small muted" style={{ width: 40, textAlign: 'right' }}>{count}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </>
  )
}
