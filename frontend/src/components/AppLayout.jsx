/**
 * MediMind - application shell.
 *
 * Premium navy sidebar (logo, navigation, live AI status, user block,
 * logout) + minimal topbar (breadcrumb, notification icon, avatar) +
 * responsive drawer / bottom-nav on small screens.
 */

import { useEffect, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext.jsx'
import { useAIStatus } from '../context/AIStatusContext.jsx'
import { LanguageSelector } from './VoiceControls.jsx'
import Logo from './Logo.jsx'
import Footer from './Footer.jsx'
import {
  IconActivity,
  IconBell,
  IconBot,
  IconBrain,
  IconCalendar,
  IconCpu,
  IconDashboard,
  IconFileText,
  IconGlobe,
  IconHeart,
  IconInfo,
  IconLock,
  IconLogout,
  IconMenu,
  IconMic,
  IconPulse,
  IconShield,
  IconSmile,
  IconStethoscope,
  IconUser,
  IconUsers,
} from './Icons.jsx'

const PATIENT_NAV = [
  { to: '/', label: 'Dashboard', icon: IconDashboard, end: true },
  { to: '/symptom-checker', label: 'Symptom Checker', icon: IconStethoscope },
  { to: '/voice-assessment', label: 'Voice Assessment', icon: IconMic },
  { to: '/assistant', label: 'AI Assistant', icon: IconBot },
  { to: '/prediction', label: 'Prediction', routeMatch: '/prediction', icon: IconBrain },
  { to: '/medical-reports', label: 'Medical Reports', routeMatch: '/medical-reports', icon: IconFileText },
  { to: '/cardiac', label: 'Cardiac Dashboard', icon: IconHeart },
  { to: '/cardiac/knowledge', label: 'Cardiac Knowledge', icon: IconInfo },
  { to: '/diabetes', label: 'Diabetes Dashboard', icon: IconActivity },
  { to: '/diabetes/knowledge', label: 'Diabetes Knowledge', icon: IconInfo },
  { to: '/clinical-history', label: 'Clinical History', icon: IconActivity },
  { to: '/health-timeline', label: 'Health Timeline', icon: IconCalendar },
  { to: '/monitoring', label: 'Monitoring', icon: IconPulse },
  { to: '/alerts', label: 'Alerts', icon: IconBell },
  { to: '/health-summary', label: 'Health Summary', icon: IconSmile },
  { to: '/reports', label: 'Reports', icon: IconFileText },
  { to: '/settings/voice', label: 'Voice Settings', icon: IconGlobe },
  { to: '/transparency', label: 'AI Transparency', icon: IconInfo },
  { to: '/profile', label: 'Profile', icon: IconUser },
]

const DOCTOR_NAV = [
  { to: '/doctor', label: 'Doctor Dashboard', icon: IconDashboard, end: true },
  { to: '/doctor/patients', label: 'Patients', icon: IconUsers },
  { to: '/doctor/medical-reports', label: 'Medical Reports', icon: IconFileText },
  { to: '/doctor/clinical-review', label: 'Clinical Review', icon: IconBrain },
  { to: '/alerts', label: 'Alerts', icon: IconBell },
  { to: '/health-timeline', label: 'Health Timeline', icon: IconCalendar },
  { to: '/reports', label: 'Reports', icon: IconFileText },
  { to: '/settings/voice', label: 'Voice & Dictation', icon: IconGlobe },
  { to: '/transparency', label: 'AI Transparency', icon: IconInfo },
  { to: '/profile', label: 'Profile', icon: IconUser },
]

const ADMIN_NAV = [
  { to: '/admin', label: 'Admin Dashboard', icon: IconDashboard, end: true },
  { to: '/admin/users', label: 'Users', icon: IconUsers },
  { to: '/admin/doctors', label: 'Doctors', icon: IconStethoscope },
  { to: '/model-lab', label: 'Model Lab', icon: IconCpu },
  { to: '/admin/feedback', label: 'Feedback', icon: IconSmile },
  { to: '/admin/audit-logs', label: 'Audit Logs', icon: IconLock },
  { to: '/admin/analytics', label: 'System Analytics', icon: IconActivity },
  { to: '/admin/model-info', label: 'Model Information', icon: IconBrain },
  { to: '/admin/voice-analytics', label: 'Voice Analytics', icon: IconMic },
  { to: '/admin/report-analytics', label: 'Report Analytics', icon: IconFileText },
  { to: '/admin/medical-knowledge', label: 'Medical Knowledge', icon: IconFileText },
  { to: '/admin/clinical-knowledge', label: 'Clinical Knowledge', icon: IconBrain },
  { to: '/doctor/clinical-review', label: 'Clinical Review', icon: IconBrain },
  { to: '/admin/data-quality', label: 'Data Quality', icon: IconActivity },
  { to: '/admin/ai-health', label: 'AI Health', icon: IconBot },
  { to: '/transparency', label: 'AI Transparency', icon: IconInfo },
  { to: '/profile', label: 'Profile', icon: IconUser },
]

const NAV_BY_ROLE = {
  PATIENT: PATIENT_NAV,
  DOCTOR: DOCTOR_NAV,
  ADMIN: ADMIN_NAV,
}

const ROLE_LABELS = {
  PATIENT: 'Patient Account',
  DOCTOR: 'Healthcare Professional',
  ADMIN: 'Administrator',
}

const PAGE_META = {
  '/': { title: 'Dashboard', crumb: 'Home' },
  '/symptom-checker': { title: 'AI Health Assessment', crumb: 'Assessment' },
  '/assistant': { title: 'AI Assistant', crumb: 'Assistant' },
  '/prediction': { title: 'AI Health Assessment', crumb: 'Assessment / Results' },
  '/reports': { title: 'Health Assessment Reports', crumb: 'Reports' },
  '/profile': { title: 'My Profile', crumb: 'Account' },
  '/doctor': { title: 'Doctor Dashboard', crumb: 'Clinical Workspace' },
  '/doctor/patients': { title: 'My Patients', crumb: 'Clinical / Patients' },
  '/admin': { title: 'Admin Dashboard', crumb: 'Administration' },
  '/admin/users': { title: 'User Management', crumb: 'Administration / Users' },
  '/admin/doctors': { title: 'Doctor Management', crumb: 'Administration / Doctors' },
  '/admin/audit-logs': { title: 'Audit Logs', crumb: 'Administration / Security' },
  '/admin/feedback': { title: 'Feedback Review', crumb: 'Administration / Feedback' },
  '/admin/analytics': { title: 'System Analytics', crumb: 'Administration / Analytics' },
  '/model-lab': { title: 'Model Laboratory', crumb: 'AI / Models' },
  '/admin/model-info': { title: 'Model Information', crumb: 'Administration / AI' },
  '/health-timeline': { title: 'Health Timeline', crumb: 'My Health / History' },
  '/monitoring': { title: 'Health Monitoring', crumb: 'My Health / Monitoring' },
  '/alerts': { title: 'Health Alerts', crumb: 'My Health / Alerts' },
  '/health-summary': { title: 'Personalized Health Summary', crumb: 'My Health / Summary' },
  '/medical-reports': { title: 'Medical Reports', crumb: 'My Health / Specialist Reports' },
  '/cardiac': { title: 'Cardiac Dashboard', crumb: 'My Health / Cardiac' },
  '/diabetes': { title: 'Diabetes Dashboard', crumb: 'My Health / Diabetes' },
  '/diabetes/knowledge': { title: 'Diabetes Knowledge', crumb: 'My Health / Diabetes' },
  '/doctor/medical-reports': { title: 'Patient Medical Reports', crumb: 'Clinical / Medical Reports' },
  '/transparency': { title: 'MediMind AI Transparency Center', crumb: 'AI / Transparency' },
  '/voice-assessment': { title: 'Voice Assessment', crumb: 'Assessment / Voice' },
  '/settings/voice': { title: 'Voice Settings', crumb: 'Account / Voice' },
  '/admin/voice-analytics': { title: 'Voice Analytics', crumb: 'Administration / Voice' },
  '/admin/report-analytics': { title: 'Medical Report Analytics', crumb: 'Administration / Reports' },
  '/admin/clinical-knowledge': { title: 'Clinical Knowledge Center', crumb: 'Administration / Clinical Knowledge' },
  '/doctor/clinical-review': { title: 'Clinical Review', crumb: 'Clinical / Evidence Review' },
  '/cardiac/knowledge': { title: 'Cardiac Knowledge', crumb: 'My Health / Cardiac' },
  '/clinical-history': { title: 'Clinical History', crumb: 'My Health / Clinical Data' },
  '/admin/data-quality': { title: 'Data Quality', crumb: 'Administration / Quality' },
  '/admin/ai-health': { title: 'AI System Health', crumb: 'Administration / AI' },
  '/admin/medical-knowledge': { title: 'Medical Knowledge Sources', crumb: 'Administration / Knowledge' },
}

// Detail pages are dynamic (:id), so they cannot live in the exact-match map.
function pageMetaFor(pathname) {
  if (PAGE_META[pathname]) return PAGE_META[pathname]
  if (pathname.startsWith('/reports/')) {
    return { title: 'Report Details', crumb: 'Reports / Detail' }
  }
  if (pathname.startsWith('/medical-reports/')) {
    return { title: 'Medical Report', crumb: 'My Health / Report' }
  }
  if (pathname.startsWith('/doctor/patients/')) {
    return { title: 'Patient Chart', crumb: 'Clinical / Patient' }
  }
  // Unknown route: name the workspace, never a misleading "Report Details".
  return { title: 'MediMind', crumb: 'Workspace' }
}

function initialsOf(name) {
  return (
    (name || 'U')
      .split(' ')
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join('') || 'U'
  )
}

export default function AppLayout({ children }) {
  const { user, role, logout } = useAuth()
  const location = useLocation()
  const [drawerOpen, setDrawerOpen] = useState(false)
  // MediMind 6.5: AI availability comes from the dedicated gateway status
  // (partial availability aware - chat outage ≠ app outage)
  const { aiStatus } = useAIStatus()

  const NAV_ITEMS = NAV_BY_ROLE[role] || PATIENT_NAV

  useEffect(() => {
    setDrawerOpen(false)
  }, [location.pathname])

  const meta = pageMetaFor(location.pathname)
  const isDetail = !PAGE_META[location.pathname]

  return (
    <div className="app-shell">
      {/* Mobile backdrop */}
      {drawerOpen && (
        <button
          type="button"
          className="sidebar-backdrop"
          aria-label="Close navigation"
          onClick={() => setDrawerOpen(false)}
        />
      )}

      <aside className={`sidebar${drawerOpen ? ' open' : ''}`} aria-label="Primary navigation">
        <div className="sidebar-brand">
          <Logo size={38} radius={11} />
          <div>
            <span className="brand-name">MediMind</span>
            <span className="brand-tag">Intelligent Healthcare · AI</span>
          </div>
        </div>

        <nav className="sidebar-nav">
          <div className="sidebar-nav-label">{role === 'ADMIN' ? 'Administration' : role === 'DOCTOR' ? 'Clinical' : 'Platform'}</div>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `nav-item${isActive || (item.routeMatch && location.pathname.startsWith(item.routeMatch)) ? ' active' : ''}`
                }
              >
                <Icon size={19} />
                {item.label}
              </NavLink>
            )
          })}
        </nav>

        <div className={`sidebar-ai-status${aiStatus === 'unavailable' || aiStatus === 'fallback' ? ' degraded' : ''}`} role="status">
          <span className={`status-dot${aiStatus === 'available' ? ' pulse' : aiStatus === 'unavailable' ? ' offline' : ''}`} />
          {aiStatus === 'loading' && 'Checking AI status…'}
          {aiStatus === 'available' && 'AI Systems Operational'}
          {aiStatus === 'degraded' && 'AI Limited Mode'}
          {aiStatus === 'fallback' && 'AI Limited Mode (local)'}
          {aiStatus === 'unavailable' && 'AI Systems Unavailable'}
        </div>

        <div className="sidebar-help">
          <strong>AI-generated preliminary assessment</strong>
          Not a medical diagnosis. Your assessment is based on the symptoms you provide.
        </div>

        <div className="sidebar-footer">
          <div className="sidebar-user">
            <span className="avatar avatar-sm">{initialsOf(user?.name)}</span>
            <div className="sidebar-user-meta">
              <div className="user-name">{user?.name}</div>
              <div className="user-mail">{ROLE_LABELS[role] || user?.email}</div>
            </div>
          </div>
          <button type="button" className="sidebar-logout" onClick={logout}>
            <IconLogout size={15} />
            Logout
          </button>
        </div>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-btn mobile-menu-btn"
              aria-label="Open navigation"
              onClick={() => setDrawerOpen(true)}
            >
              <IconMenu size={18} />
            </button>
            <div>
              <div className="topbar-breadcrumb" aria-hidden="true">
                MediMind <span className="crumb-sep">/</span> {meta.crumb}
                {isDetail && <span className="crumb-sep"> / Detail</span>}
              </div>
              <h1>{meta.title}</h1>
            </div>
          </div>

          <div className="topbar-right">
            <span className="badge badge-muted hidden-sm">
              <IconShield size={13} />
              {role === 'ADMIN' ? 'Admin Console' : role === 'DOCTOR' ? 'Clinical Workspace' : 'Preliminary Assessment Only'}
              <IconBell size={0} style={{ display: 'none' }} />
            </span>
            {/* MediMind 5.0: global language selector (persisted per user) */}
            <LanguageSelector compact />
            <button type="button" className="icon-btn" aria-label="Notifications">
              <IconBell size={18} />
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label="About MediMind"
              title="About MediMind"
              onClick={() => window.dispatchEvent(new CustomEvent('medimind:about'))}
            >
              <IconInfo size={18} />
            </button>
            <button
              type="button"
              className="topbar-user"
              aria-label="Account"
              onClick={() => {
                window.location.hash = ''
                window.location.assign('/profile')
              }}
            >
              <span className="avatar avatar-sm">{initialsOf(user?.name)}</span>
              <span className="user-name">{user?.name}</span>
            </button>
          </div>
        </header>

        <main className="page page-enter" key={location.pathname}>
          {children}
        </main>

        <Footer />
      </div>

      {/* Mobile bottom navigation */}
      <nav className="bottom-nav" aria-label="Mobile navigation">
        {NAV_ITEMS.filter((item) => item.to !== '/profile').map((item) => {
          const Icon = item.icon
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `bottom-nav-item${isActive || (item.routeMatch && location.pathname.startsWith(item.routeMatch)) ? ' active' : ''}`
              }
            >
              <Icon size={20} />
              {item.label.split(' ')[0]}
            </NavLink>
          )
        })}
        <NavLink to="/profile" className="bottom-nav-item">
          <IconUser size={20} />
          Profile
        </NavLink>
      </nav>
    </div>
  )
}
