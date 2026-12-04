import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MotionConfig } from 'motion/react'
import { Toaster } from 'sonner'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { RequireAuth } from '@/features/auth/auth'
import { AuditLogPage } from '@/features/audit/AuditLogPage'
import { AcceptInvitePage, ChangePasswordPage, ForgotPasswordPage, LoginPage, RegisterPage, ResetPasswordPage, VerifyEmailPage } from '@/features/auth/AuthPages'
import { NotificationsPage } from '@/features/notifications/NotificationsPage'
import { PublicSharePage } from '@/features/share/PublicSharePage'
import { ReminderRulesPage } from '@/features/settings/ReminderRulesPage'
import { ComplaintDetailPage } from '@/features/complaints/ComplaintDetailPage'
import { ComplaintsPage } from '@/features/complaints/ComplaintsPage'
import { CustomFieldsPage } from '@/features/settings/CustomFieldsPage'
import { ComplaintSettingsPage } from '@/features/settings/ComplaintSettingsPage'
import { CustomersPage } from '@/features/customers/CustomersPage'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { Home } from '@/features/landing/Home'
import { EightDDetailPage } from '@/features/eight-d/EightDDetailPage'
import { EightDListPage } from '@/features/eight-d/EightDListPage'
import { TasksPage } from '@/features/tasks/TasksPage'
import { EmployeesPage } from '@/features/employees/EmployeesPage'
import { OrganizationPage } from '@/features/org/OrganizationPage'
import { RolesPage } from '@/features/roles/RolesPage'
import { AppLayout } from '@/layout/AppLayout'

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } })

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <MotionConfig reducedMotion="user">
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/accept-invite" element={<AcceptInvitePage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
          <Route path="/verify-email" element={<VerifyEmailPage />} />
          <Route path="/s/:token" element={<PublicSharePage />} />
          <Route element={<RequireAuth />}>
            <Route path="/change-password" element={<ChangePasswordPage />} />
            <Route path="/:slug" element={<AppLayout />}>
              <Route index element={<Navigate to="dashboard" replace />} />
              <Route path="dashboard" element={<DashboardPage />} />
              <Route path="customers" element={<CustomersPage />} />
              <Route path="complaints" element={<ComplaintsPage />} />
              <Route path="complaints/:id" element={<ComplaintDetailPage />} />
              <Route path="eight-d" element={<EightDListPage />} />
              <Route path="eight-d/:id" element={<EightDDetailPage />} />
              <Route path="tasks" element={<TasksPage />} />
              <Route path="notifications" element={<NotificationsPage />} />
              <Route path="employees" element={<EmployeesPage />} />
              <Route path="roles" element={<RolesPage />} />
              <Route path="organization" element={<OrganizationPage />} />
              <Route path="settings/complaints" element={<ComplaintSettingsPage />} />
              <Route path="settings/reminders" element={<ReminderRulesPage />} />
              <Route path="settings/custom-fields" element={<CustomFieldsPage />} />
              <Route path="audit" element={<AuditLogPage />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
      <Toaster position="bottom-right" closeButton toastOptions={{ classNames: { toast: '!rounded-2xl !border-slate-200 !shadow-[var(--shadow-pop)] !font-sans' } }} />
      </MotionConfig>
    </QueryClientProvider>
  )
}
