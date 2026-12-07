/**
 * MediMind - reusable loading indicator.
 *
 * Shows a spinner with a human-friendly, stage-appropriate message so
 * users never think the app has frozen.
 */

export default function Loading({ message = 'Loading…', fullPage = false }) {
  return (
    <div className={fullPage ? 'loading' : 'loading'} role="status" aria-live="polite">
      <div className="spinner" />
      <p>{message}</p>
    </div>
  )
}
