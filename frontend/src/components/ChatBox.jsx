/**
 * MediMind - reusable chat box.
 *
 * Manages conversation state and rendering; message handling is via the
 * onSend(message) callback so the page controls the backend calls.
 */

import { useEffect, useRef, useState } from 'react'

export default function ChatBox({ messages, onSend, sending, disabled, placeholder }) {
  const [draft, setDraft] = useState('')
  const bottomRef = useRef(null)

  // Auto-scroll to the newest message
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  const handleSend = (event) => {
    event.preventDefault()
    const text = draft.trim()
    if (!text || sending || disabled) return
    setDraft('')
    onSend(text)
  }

  return (
    <div className="chat-window">
      <div className="chat-messages">
        {messages.map((message) => (
          <div key={message.id} className={`chat-msg chat-msg-${message.role}`}>
            {message.text}
          </div>
        ))}
        {sending && (
          <div className="chat-msg chat-msg-ai" aria-label="Assistant is typing">
            <span className="typing-dots">
              <span /><span /><span />
            </span>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form className="chat-input-bar" onSubmit={handleSend}>
        <input
          type="text"
          value={draft}
          placeholder={placeholder || 'Describe how you are feeling…'}
          onChange={(e) => setDraft(e.target.value)}
          disabled={sending || disabled}
          aria-label="Message"
        />
        <button className="btn btn-primary" type="submit" disabled={sending || disabled || !draft.trim()}>
          Send
        </button>
      </form>
    </div>
  )
}
