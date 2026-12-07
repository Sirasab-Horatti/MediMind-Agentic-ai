/**
 * MediMind - shared state panels.
 *
 * EmptyState / ErrorState / LoadingState keep the professional, calm
 * tone across pages: no raw backend errors, friendly empty messages
 * with clear next actions.
 *
 * MediMind 6.5: the generic error title no longer claims an AI outage.
 * AI availability is shown ONLY by the dedicated AI status components
 * (see AIStatus.jsx) so a non-AI failure can never masquerade as one.
 */

import { IconAlertCircle, IconRefresh } from './Icons.jsx'

export function EmptyState({ icon: Icon, title, text, action }) {
  return (
    <div className="state-panel empty" role="status">
      <div className="state-icon">{Icon && <Icon size={27} />}</div>
      <h3>{title}</h3>
      {text && <p>{text}</p>}
      {action}
    </div>
  )
}

export function ErrorState({ title = 'Something went wrong', text = 'Please try again in a moment.', onRetry }) {
  return (
    <div className="state-panel error" role="alert">
      <div className="state-icon"><IconAlertCircle size={27} /></div>
      <h3>{title}</h3>
      <p>{text}</p>
      {onRetry && (
        <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
          <IconRefresh size={15} />
          Try again
        </button>
      )}
    </div>
  )
}

export function LoadingState({ label = 'Loading…' }) {
  return (
    <div className="loading" role="status" aria-live="polite">
      <div className="spinner" />
      <p>{label}</p>
    </div>
  )
}
