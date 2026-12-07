/**
 * MediMind 4.0 - application routes with role-based access control.
 *
 * Public routes:   /login, /register
 * Patient app:     Dashboard, Health Assessment, AI Assistant, Predictions,
 *                  Reports, Profile
 * Doctor routes:   /doctor/* (backend re-verifies the role on every call)
 * Admin routes:    /admin/*, /model-lab, /transparency
 *
 * Route guards hide unauthorized pages from the UI, but every API behind
 * them enforces authentication + role + ownership on the backend, so
 * guarding here is convenience - never the actual security boundary.
 *
 * Pages are lazy-loaded (React.lazy) so each route ships as its own
 * chunk; the shell stays instantly available.
 */

import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import AppLayout from './components/AppLayout.jsx'
import { EmptyState, LoadingState } from './components/States.jsx'
import { useAuth } from './context/AuthContext.jsx'
import { Link } from 'react-router-dom'

const ChatAssistant = lazy(() => import('./pages/ChatAssistant.jsx'))
const Dashboard = lazy(() => import('./pages/Dashboard.jsx'))
const Login = lazy(() => import('./pages/Login.jsx'))
const Prediction = lazy(() => import('./pages/Prediction.jsx'))
const Profile = lazy(() => import('./pages/Profile.jsx'))
const Register = lazy(() => import('./pages/Register.jsx'))
const Reports = lazy(() => import('./pages/Reports.jsx'))
const SymptomChecker = lazy(() => import('./pages/SymptomChecker.jsx'))

// 4.0 role-scoped pages
const Alerts = lazy(() => import('./pages/Alerts.jsx'))
const AdminDashboard = lazy(() => import('./pages/AdminDashboard.jsx'))
const AdminUsers = lazy(() => import('./pages/AdminUsers.jsx'))
const AdminDoctors = lazy(() => import('./pages/AdminDoctors.jsx'))
const AuditLogs = lazy(() => import('./pages/AuditLogs.jsx'))
const AdminFeedback = lazy(() => import('./pages/AdminFeedback.jsx'))
const AdminAnalytics = lazy(() => import('./pages/AdminAnalytics.jsx'))
const ModelLab = lazy(() => import('./pages/ModelLab.jsx'))
const Transparency = lazy(() => import('./pages/Transparency.jsx'))
const DoctorDashboard = lazy(() => import('./pages/DoctorDashboard.jsx'))
const HealthTimeline = lazy(() => import('./pages/HealthTimeline.jsx'))
const HealthSummary = lazy(() => import('./pages/HealthSummary.jsx'))
const Monitoring = lazy(() => import('./pages/Monitoring.jsx'))
// 5.0 voice pages
const AdminVoiceAnalytics = lazy(() => import('./pages/AdminVoiceAnalytics.jsx'))
const VoiceAssessment = lazy(() => import('./pages/VoiceAssessment.jsx'))
const VoiceSettings = lazy(() => import('./pages/VoiceSettings.jsx'))
// 6.0 specialized medical report pages
const MedicalReports = lazy(() => import('./pages/MedicalReports.jsx'))
const MedicalReportDetail = lazy(() => import('./pages/MedicalReportDetail.jsx'))
const CardiacDashboard = lazy(() => import('./pages/CardiacDashboard.jsx'))
const DoctorMedicalReports = lazy(() => import('./pages/DoctorMedicalReports.jsx'))
const ClinicalReview = lazy(() => import('./pages/ClinicalReview.jsx'))
const AdminReportAnalytics = lazy(() => import('./pages/AdminReportAnalytics.jsx'))
// 6.5 AI reliability
const AdminAIHealth = lazy(() => import('./pages/AdminAIHealth.jsx'))
// 7.0 evidence-grounded knowledge
const CardiacKnowledge = lazy(() => import('./pages/CardiacKnowledge.jsx'))
const AdminMedicalKnowledge = lazy(() => import('./pages/AdminMedicalKnowledge.jsx'))
// 8.0 clinical data intelligence
const ClinicalHistory = lazy(() => import('./pages/ClinicalHistory.jsx'))
const AdminDataQuality = lazy(() => import('./pages/AdminDataQuality.jsx'))
const AdminClinicalKnowledge = lazy(() => import('./pages/AdminClinicalKnowledge.jsx'))
// 8.5 diabetes specialized intelligence
const DiabetesDashboard = lazy(() => import('./pages/DiabetesDashboard.jsx'))
const DiabetesKnowledge = lazy(() => import('./pages/DiabetesKnowledge.jsx'))

/** Shown while the stored session is validated, so no page renders with a dead token. */
function FullScreenLoader({ label = 'Restoring your session…' }) {
  return (
    <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--bg)' }}>
      <LoadingState label={label} />
    </div>
  )
}

function ProtectedRoute({ children, allow }) {
  const { user, role, ready, sessionReason } = useAuth()
  const location = useLocation()

  // Wait for the session check: rendering a page with an expired token is
  // what produced "Could not load … / session expired" on every screen.
  if (!ready) return <FullScreenLoader />

  if (!user) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search || ''}`, reason: sessionReason }}
      />
    )
  }

  if (allow && !allow.includes(role)) {
    return (
      <AppLayout>
        <div className="card" style={{ margin: '40px auto', maxWidth: 560 }}>
          <EmptyState
            icon={() => null}
            title="This area requires a different role"
            text={`Your account role (${role}) does not have access to this section. All access attempts are authorized on the server.`}
            action={<Link to="/" className="btn btn-primary btn-sm">Back to my dashboard</Link>}
          />
        </div>
      </AppLayout>
    )
  }
  return <AppLayout>{children}</AppLayout>
}

function PublicRoute({ children }) {
  const { user, ready } = useAuth()
  if (!ready) return <FullScreenLoader label="Loading MediMind…" />
  if (user) return <Navigate to="/" replace />
  return children
}

/** `/` lands every role on its own workspace. */
function RoleHome() {
  const { user, role, ready, sessionReason } = useAuth()
  if (!ready) return <FullScreenLoader />
  if (!user) {
    return <Navigate to="/login" replace state={{ from: '/', reason: sessionReason }} />
  }
  if (role === 'ADMIN') return <Navigate to="/admin" replace />
  if (role === 'DOCTOR') return <Navigate to="/doctor" replace />
  return <AppLayout><Dashboard /></AppLayout>
}

export default function App() {
  return (
    <Suspense
      fallback={<FullScreenLoader label="Loading MediMind…" />}
    >
      <Routes>
        <Route path="/login" element={<PublicRoute><Login /></PublicRoute>} />
        <Route path="/register" element={<PublicRoute><Register /></PublicRoute>} />

        {/* Patient workspace (doctors/admins are redirected to theirs) */}
        <Route path="/" element={<RoleHome />} />
        <Route path="/symptom-checker" element={<ProtectedRoute><SymptomChecker /></ProtectedRoute>} />
        <Route path="/assistant" element={<ProtectedRoute><ChatAssistant /></ProtectedRoute>} />
        <Route path="/voice-assessment" element={<ProtectedRoute><VoiceAssessment /></ProtectedRoute>} />
        <Route path="/settings/voice" element={<ProtectedRoute><VoiceSettings /></ProtectedRoute>} />
        <Route path="/prediction" element={<ProtectedRoute><Prediction /></ProtectedRoute>} />
        <Route path="/reports" element={<ProtectedRoute><Reports /></ProtectedRoute>} />
        <Route path="/reports/:id" element={<ProtectedRoute><Reports /></ProtectedRoute>} />
        <Route path="/profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />
        <Route path="/health-timeline" element={<ProtectedRoute><HealthTimeline /></ProtectedRoute>} />
        <Route path="/monitoring" element={<ProtectedRoute><Monitoring /></ProtectedRoute>} />
        <Route path="/alerts" element={<ProtectedRoute><Alerts /></ProtectedRoute>} />
        <Route path="/health-summary" element={<ProtectedRoute><HealthSummary /></ProtectedRoute>} />

        {/* MediMind 6.0: specialized medical reports (patient workspace) */}
        <Route path="/medical-reports" element={<ProtectedRoute><MedicalReports /></ProtectedRoute>} />
        <Route path="/medical-reports/:id" element={<ProtectedRoute><MedicalReportDetail /></ProtectedRoute>} />
        <Route path="/cardiac" element={<ProtectedRoute><CardiacDashboard /></ProtectedRoute>} />
        <Route path="/cardiac/knowledge" element={<ProtectedRoute><CardiacKnowledge /></ProtectedRoute>} />
        <Route path="/diabetes" element={<ProtectedRoute><DiabetesDashboard /></ProtectedRoute>} />
        <Route path="/diabetes/knowledge" element={<ProtectedRoute><DiabetesKnowledge /></ProtectedRoute>} />
        <Route path="/clinical-history" element={<ProtectedRoute><ClinicalHistory /></ProtectedRoute>} />
        <Route path="/admin/data-quality" element={<ProtectedRoute allow={['ADMIN']}><AdminDataQuality /></ProtectedRoute>} />
        <Route path="/admin/clinical-knowledge" element={<ProtectedRoute allow={['ADMIN']}><AdminClinicalKnowledge /></ProtectedRoute>} />

        {/* Doctor workspace (backend enforces assignment-level access) */}
        <Route path="/doctor" element={<ProtectedRoute allow={['DOCTOR', 'ADMIN']}><DoctorDashboard /></ProtectedRoute>} />
        <Route path="/doctor/patients" element={<ProtectedRoute allow={['DOCTOR', 'ADMIN']}><DoctorDashboard /></ProtectedRoute>} />
        <Route path="/doctor/patients/:id" element={<ProtectedRoute allow={['DOCTOR', 'ADMIN']}><DoctorDashboard /></ProtectedRoute>} />
        <Route path="/doctor/medical-reports" element={<ProtectedRoute allow={['DOCTOR', 'ADMIN']}><DoctorMedicalReports /></ProtectedRoute>} />
        <Route path="/doctor/clinical-review" element={<ProtectedRoute allow={['DOCTOR', 'ADMIN']}><ClinicalReview /></ProtectedRoute>} />

        {/* Admin console (backend enforces ADMIN on every endpoint) */}
        <Route path="/admin" element={<ProtectedRoute allow={['ADMIN']}><AdminDashboard /></ProtectedRoute>} />
        <Route path="/admin/users" element={<ProtectedRoute allow={['ADMIN']}><AdminUsers /></ProtectedRoute>} />
        <Route path="/admin/doctors" element={<ProtectedRoute allow={['ADMIN']}><AdminDoctors /></ProtectedRoute>} />
        <Route path="/admin/audit-logs" element={<ProtectedRoute allow={['ADMIN']}><AuditLogs /></ProtectedRoute>} />
        <Route path="/admin/feedback" element={<ProtectedRoute allow={['ADMIN']}><AdminFeedback /></ProtectedRoute>} />
        <Route path="/admin/analytics" element={<ProtectedRoute allow={['ADMIN']}><AdminAnalytics /></ProtectedRoute>} />
        <Route path="/admin/voice-analytics" element={<ProtectedRoute allow={['ADMIN']}><AdminVoiceAnalytics /></ProtectedRoute>} />
        <Route path="/admin/report-analytics" element={<ProtectedRoute allow={['ADMIN']}><AdminReportAnalytics /></ProtectedRoute>} />
        <Route path="/admin/ai-health" element={<ProtectedRoute allow={['ADMIN']}><AdminAIHealth /></ProtectedRoute>} />
        <Route path="/admin/medical-knowledge" element={<ProtectedRoute allow={['ADMIN']}><AdminMedicalKnowledge /></ProtectedRoute>} />
        <Route path="/model-lab" element={<ProtectedRoute allow={['ADMIN']}><ModelLab /></ProtectedRoute>} />
        <Route path="/admin/model-info" element={<ProtectedRoute allow={['ADMIN']}><ModelLab /></ProtectedRoute>} />

        {/* Shared transparency page (all roles) */}
        <Route path="/transparency" element={<ProtectedRoute><Transparency /></ProtectedRoute>} />

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}
