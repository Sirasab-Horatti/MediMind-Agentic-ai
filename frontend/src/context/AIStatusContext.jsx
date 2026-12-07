/**
 * MediMind 6.5 - AIStatusContext.
 *
 * Single source of truth for conversational-AI availability across the
 * app. States:
 *
 *   loading       - first check in flight
 *   available     - gateway healthy (primary provider or local engines)
 *   degraded      - gateway healthy but the primary provider is flapping
 *   fallback      - serving deterministic local responses (primary down)
 *   unavailable   - the gateway itself could not be reached
 *
 * IMPORTANT: this describes ONLY the conversational AI layer. Symptom
 * extraction, ML prediction, report analysis, monitoring and alerts are
 * independent services and remain usable in every state (partial
 * availability - spec section 6).
 *
 * Polling is deliberately lazy: one check on mount, a re-check on window
 * focus after 30s of staleness, and manual retry() - no aggressive
 * polling loops (spec section 33).
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { aiAPI } from '../services/api.js'

const AIStatusContext = createContext(null)

const STALE_MS = 30000

export function AIStatusProvider({ children }) {
  const [state, setState] = useState({
    status: 'loading', // loading | available | degraded | fallback | unavailable
    provider: null,
    fallbackAvailable: true,
    detail: null,
    lastCheckedAt: null,
  })
  const lastFetchRef = useRef(0)
  const mountedRef = useRef(true)

  const applyHealth = useCallback((health) => {
    lastFetchRef.current = Date.now()
    const raw = String(health?.status || '').toUpperCase()
    let status = 'unavailable'
    if (raw === 'AVAILABLE') status = 'available'
    else if (raw === 'DEGRADED') status = 'degraded'
    else if (raw === 'FALLBACK') status = 'fallback'
    setState({
      status,
      provider: health?.provider || null,
      fallbackAvailable: health?.fallback_available !== false,
      detail: health || null,
      lastCheckedAt: new Date().toISOString(),
    })
  }, [])

  const check = useCallback(async ({ force = false } = {}) => {
    if (!force && Date.now() - lastFetchRef.current < STALE_MS) return
    try {
      const health = await aiAPI.health()
      if (mountedRef.current) applyHealth(health)
    } catch {
      // The gateway endpoint itself is unreachable (backend down / offline)
      if (mountedRef.current) {
        lastFetchRef.current = Date.now()
        setState((prev) => ({
          ...prev,
          status: 'unavailable',
          lastCheckedAt: new Date().toISOString(),
        }))
      }
    }
  }, [applyHealth])

  const retry = useCallback(() => check({ force: true }), [check])

  useEffect(() => {
    mountedRef.current = true
    check({ force: true })
    const onFocus = () => check()
    window.addEventListener('focus', onFocus)
    return () => {
      mountedRef.current = false
      window.removeEventListener('focus', onFocus)
    }
  }, [check])

  const value = useMemo(() => ({
    aiStatus: state.status,
    provider: state.provider,
    fallbackAvailable: state.fallbackAvailable,
    detail: state.detail,
    lastCheckedAt: state.lastCheckedAt,
    retry,
    check,
  }), [state, retry, check])

  return <AIStatusContext.Provider value={value}>{children}</AIStatusContext.Provider>
}

export function useAIStatus() {
  const ctx = useContext(AIStatusContext)
  if (!ctx) {
    // Defensive default so pages render even if the provider is missing
    return {
      aiStatus: 'loading',
      provider: null,
      fallbackAvailable: true,
      detail: null,
      lastCheckedAt: null,
      retry: () => {},
      check: () => {},
    }
  }
  return ctx
}
