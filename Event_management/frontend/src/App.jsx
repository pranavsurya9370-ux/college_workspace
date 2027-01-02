import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import { ConfigProvider } from './context/ConfigContext'
import { ToastProvider } from './context/ToastContext'
import ProtectedRoute from './components/ProtectedRoute'

import LoginPage from './pages/auth/LoginPage'
import RegisterPage from './pages/auth/RegisterPage'
import SetupAdminPage from './pages/auth/SetupAdminPage'

import StudentEventsPage from './pages/student/StudentEventsPage'
import StudentEventDetailPage from './pages/student/StudentEventDetailPage'
import StudentMyRegistrationsPage from './pages/student/StudentMyRegistrationsPage'
import StudentMyCertificatesPage from './pages/student/StudentMyCertificatesPage'

import DashboardPage from './pages/admin/DashboardPage'
import EventsListPage from './pages/admin/EventsListPage'
import EventCreatePage from './pages/admin/EventCreatePage'
import EventEditPage from './pages/admin/EventEditPage'
import EventDetailPage from './pages/admin/EventDetailPage'
import RegistrationsPage from './pages/admin/RegistrationsPage'
import ParticipantsPage from './pages/admin/ParticipantsPage'
import AttendancePage from './pages/admin/AttendancePage'
import CertificatesPage from './pages/admin/CertificatesPage'
import CertificateTemplatesPage from './pages/admin/CertificateTemplatesPage'
import EmailHistoryPage from './pages/admin/EmailHistoryPage'
import FeedbackPage from './pages/admin/FeedbackPage'
import PaymentsPage from './pages/admin/PaymentsPage'
import CoordinatorsPage from './pages/admin/CoordinatorsPage'
import UsersPage from './pages/admin/UsersPage'
import ReportsPage from './pages/admin/ReportsPage'
import SettingsPage from './pages/admin/SettingsPage'
import FeedbackFormPage from './pages/public/FeedbackFormPage'

const STAFF_ROLES = ['admin', 'coordinator']

export default function App() {
  return (
    <BrowserRouter basename={import.meta.env.BASE_URL}>
      <ConfigProvider>
        <AuthProvider>
          <ToastProvider>
            <Routes>
              {/* Public / Auth */}
              <Route path="/" element={<Navigate to="/events" replace />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/setup" element={<SetupAdminPage />} />
              <Route path="/feedback/:token" element={<FeedbackFormPage />} />

              {/* Student Portal */}
              <Route path="/events" element={<StudentEventsPage />} />
              <Route path="/events/:eventId" element={<StudentEventDetailPage />} />
              <Route
                path="/my-registrations"
                element={
                  <ProtectedRoute allowedRoles={['student']}>
                    <StudentMyRegistrationsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/my-certificates"
                element={
                  <ProtectedRoute allowedRoles={['student']}>
                    <StudentMyCertificatesPage />
                  </ProtectedRoute>
                }
              />

              {/* Admin / Event Coordinator Portal */}
              <Route
                path="/admin"
                element={<Navigate to="/admin/dashboard" replace />}
              />
              <Route
                path="/admin/dashboard"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <DashboardPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/events"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <EventsListPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/events/new"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <EventCreatePage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/events/:eventId"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <EventDetailPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/events/:eventId/edit"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <EventEditPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/registrations"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <RegistrationsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/participants"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <ParticipantsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/attendance"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <AttendancePage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/certificates"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <CertificatesPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/certificate-templates"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <CertificateTemplatesPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/email-history"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <EmailHistoryPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/feedback"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <FeedbackPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/payments"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <PaymentsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/users"
                element={
                  <ProtectedRoute allowedRoles={['admin']}>
                    <UsersPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/coordinators"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <CoordinatorsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/reports"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <ReportsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/settings"
                element={
                  <ProtectedRoute allowedRoles={STAFF_ROLES}>
                    <SettingsPage />
                  </ProtectedRoute>
                }
              />

              {/* Fallback */}
              <Route path="*" element={<Navigate to="/events" replace />} />
            </Routes>
          </ToastProvider>
        </AuthProvider>
      </ConfigProvider>
    </BrowserRouter>
  )
}
