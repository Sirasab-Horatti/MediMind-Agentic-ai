/**
 * MediMind 13.2 - centralized authentication context.
 *
 * ONE source of truth for the session used by every page:
 *   - the stored token is validated (expiry included) before any page renders
 *   - /auth/me refreshes the role/permissions on load and after long idle
 *   - a 401 anywhere ends the session exactly once and returns to /login
 *   - a 403 is an authorization problem, never treated as session expiry
 *   - logout and login propagate to other open tabs
 *
 * The API client (services/api.js) attaches the token and reports session
 * failures; this context owns the React state and the redirect.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  SESSION_CHANGED_EVENT,
  SESSION_INVALID_EVENT,
  TOKEN_KEY,
  USER_KEY,
  authAPI,
  clearSession,
  getErrorMessage,
  getLastInvalidationReason,
  getSessionStatus,
  getStoredUser,
  getToken,
  invalidateSession,
  storeSession,
} from '../services/api'

const AuthContext = createContext(null)

// Re-check the server session when the tab regains focus, but not more
// often than this (a secure page should not poll).
const REVALIDATE_AFTER_MS = 60000

export function AuthProvider({ children }) {
  const [user, setUser] = useState(getStoredUser())
  const [ready, setReady] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [sessionStatus, setSessionStatus] = useState('missing')
  const [expiresAt, setExpiresAt] = useState(null)

  const navigate = useNavigate()
  const location = useLocation()

  // Refs so event handlers always see the current location/session age.
  const locationRef = useRef(location)
  locationRef.current = location
  const lastCheckRef = useRef(0)

  // ------------------------------------------------------------------
  // Boot: validate the stored session BEFORE protected pages render.
  // ------------------------------------------------------------------
  useEffect(() => {
    let active = true
    const token = getToken()
    if (!token) {
      // A request may have discarded the token before this provider mounted
      // (child effects run first); keep that reason for the login notice.
      setSessionStatus(getLastInvalidationReason() || 'missing')
      setReady(true)
      return undefined
    }

    const { status, expiresAt: tokenExpiry } = getSessionStatus(token)
    if (status !== 'valid') {
      // Stale token left behind by a previous run: remove it instead of
      // letting every page fail with "session expired". invalidateSession
      // also records WHY, so a StrictMode remount still shows the right
      // message after the token is already gone.
      invalidateSession(status)
      setUser(null)
      setSessionStatus(status)
      setExpiresAt(tokenExpiry)
      setReady(true)
      return undefined
    }

    setExpiresAt(tokenExpiry)
    lastCheckRef.current = Date.now()

    authAPI
      .me()
      .then((fresh) => {
        if (!active) return
        setUser((previous) => {
          const merged = { ...(previous || {}), ...fresh }
          const currentToken = getToken()
          if (currentToken) storeSession(currentToken, merged)
          return merged
        })
        setSessionStatus('valid')
      })
      .catch((err) => {
        if (!active) return
        if (err?.kind === 'auth') {
          // The interceptor has already cleared storage; reflect it in state.
          setUser(null)
          setSessionStatus(err.sessionStatus === 'expired' ? 'expired' : 'invalid')
        }
        // Network/server failures keep the cached session: the page shows
        // the real cause and a retry, instead of logging the user out.
      })
      .finally(() => {
        if (active) setReady(true)
      })

    return () => {
      active = false
    }
    // Runs once: the session is re-validated on focus below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // ------------------------------------------------------------------
  // A session failure anywhere in the app ends it exactly once.
  // ------------------------------------------------------------------
  useEffect(() => {
    const onInvalid = (event) => {
      const reason = event?.detail?.reason === 'expired' ? 'expired' : 'invalid'
      setUser(null)
      setSessionStatus(reason)
      setError(null)

      const current = locationRef.current
      if (current.pathname === '/login' || current.pathname === '/register') return
      navigate('/login', {
        replace: true,
        state: {
          reason,
          from: `${current.pathname}${current.search || ''}`,
        },
      })
    }

    window.addEventListener(SESSION_INVALID_EVENT, onInvalid)
    return () => window.removeEventListener(SESSION_INVALID_EVENT, onInvalid)
  }, [navigate])

  // ------------------------------------------------------------------
  // Cross-tab sync: logging in or out in one tab updates the others.
  // ------------------------------------------------------------------
  useEffect(() => {
    const onStorage = (event) => {
      if (event.key && event.key !== TOKEN_KEY && event.key !== USER_KEY) return
      const token = getToken()
      if (!token) {
        setUser(null)
        setSessionStatus('missing')
        setExpiresAt(null)
        return
      }
      const { status, expiresAt: tokenExpiry } = getSessionStatus(token)
      setSessionStatus(status)
      setExpiresAt(tokenExpiry)
      setUser(status === 'valid' ? getStoredUser() : null)
    }

    const onChanged = (event) => {
      const nextUser = event?.detail?.user
      if (nextUser) setUser(nextUser)
    }

    window.addEventListener('storage', onStorage)
    window.addEventListener(SESSION_CHANGED_EVENT, onChanged)
    return () => {
      window.removeEventListener('storage', onStorage)
      window.removeEventListener(SESSION_CHANGED_EVENT, onChanged)
    }
  }, [])

  // ------------------------------------------------------------------
  // Returning to the tab re-checks the server session (role changes,
  // revocation, expiry) without polling.
  // ------------------------------------------------------------------
  useEffect(() => {
    const revalidate = () => {
      if (document.visibilityState === 'hidden') return
      if (!getToken()) return
      if (Date.now() - lastCheckRef.current < REVALIDATE_AFTER_MS) return
      lastCheckRef.current = Date.now()

      const { status } = getSessionStatus()
      if (status !== 'valid') {
        invalidateSession(status)
        return
      }

      authAPI
        .me()
        .then((fresh) => {
          setUser((previous) => ({ ...(previous || {}), ...fresh }))
          setSessionStatus('valid')
        })
        .catch(() => {
          // 401 is handled centrally; other failures leave the session alone.
        })
    }

    window.addEventListener('focus', revalidate)
    document.addEventListener('visibilitychange', revalidate)
    return () => {
      window.removeEventListener('focus', revalidate)
      document.removeEventListener('visibilitychange', revalidate)
    }
  }, [])

  const login = useCallback(async (email, password) => {
    setLoading(true)
    setError(null)
    try {
      const data = await authAPI.login({ email, password })
      storeSession(data.access_token, data.user)
      setUser(data.user)
      setSessionStatus('valid')
      setExpiresAt(getSessionStatus(data.access_token).expiresAt)
      return data.user
    } catch (err) {
      const message = getErrorMessage(err)
      setError(message)
      throw new Error(message)
    } finally {
      setLoading(false)
    }
  }, [])

  const register = useCallback(async (name, email, password, extra) => {
    setLoading(true)
    setError(null)
    try {
      const data = await authAPI.register({ name, email, password, ...(extra || {}) })
      storeSession(data.access_token, data.user)
      setUser(data.user)
      setSessionStatus('valid')
      setExpiresAt(getSessionStatus(data.access_token).expiresAt)
      return data.user
    } catch (err) {
      const message = getErrorMessage(err)
      setError(message)
      throw new Error(message)
    } finally {
      setLoading(false)
    }
  }, [])

  const logout = useCallback(async () => {
    // Best-effort server audit trail; local state is cleared regardless.
    if (getToken()) {
      try {
        await authAPI.logout()
      } catch {
        /* token may already be expired - ignore */
      }
    }
    clearSession('logout')
    setUser(null)
    setSessionStatus('missing')
    setExpiresAt(null)
    setError(null)
    navigate('/login', { replace: true })
  }, [navigate])

  // Allows pages that update the profile to refresh the shared user state.
  const updateUser = useCallback((updatedUser) => {
    setUser((previous) => ({ ...(previous || {}), ...updatedUser }))
  }, [])

  const sessionReason =
    sessionStatus === 'expired' || sessionStatus === 'invalid' ? sessionStatus : null

  const value = useMemo(
    () => ({
      user,
      role: user?.role || 'PATIENT',
      isAdmin: user?.role === 'ADMIN',
      isDoctor: user?.role === 'DOCTOR',
      isPatient: (user?.role || 'PATIENT') === 'PATIENT',
      isAuthenticated: Boolean(user) && sessionStatus === 'valid',
      token: getToken(),
      // true once the stored session has been validated (or found absent)
      ready,
      sessionStatus,
      sessionReason,
      expiresAt,
      loading,
      error,
      login,
      register,
      logout,
      setError,
      setUser: updateUser,
    }),
    [
      user,
      ready,
      sessionStatus,
      sessionReason,
      expiresAt,
      loading,
      error,
      login,
      register,
      logout,
      updateUser,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside an AuthProvider')
  return context
}
