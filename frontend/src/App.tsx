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
import { PlatformLoginPage } from '@/features/platform/PlatformLogin'
import { PlatformLayout, RequireStaff } from '@/features/platform/PlatformLayout'
import { CompaniesPage, CompanyDetailPage, SubscriptionsPage } from '@/features/platform/CompaniesPages'
import { PlansPage } from '@/features/platform/PlansPage'
import { AnalyticsPage, PlatformAuditPage, StaffPage } from '@/features/platform/OverviewPages'
import { PlatformTicketPage, SupportInboxPage } from '@/features/platform/SupportPages'
import { CompanyDataPage, GrantsPage } from '@/features/platform/GrantsPages'
import { SupportPage, SupportTicketPage } from '@/features/support/SupportPages'
import { SubscriptionPage, SupportAccessPage } from '@/features/support/AccessAndPlanPages'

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
          <Route path="/platform/login" element={<PlatformLoginPage />} />
          <Route path="/platform" element={<RequireStaff />}>
            <Route element={<PlatformLayout />}>
              <Route index element={<Navigate to="analytics" replace />} />
              <Route path="analytics" element={<AnalyticsPage />} />
              <Route path="companies" element={<CompaniesPage />} />
              <Route path="companies/:id" element={<CompanyDetailPage />} />
              <Route path="subscriptions" element={<SubscriptionsPage />} />
              <Route path="plans" element={<PlansPage />} />
              <Route path="support" element={<SupportInboxPage />} />
              <Route path="support/:id" element={<PlatformTicketPage />} />
              <Route path="grants" element={<GrantsPage />} />
              <Route path="company-data/:companyId" element={<CompanyDataPage />} />
              <Route path="staff" element={<StaffPage />} />
              <Route path="audit" element={<PlatformAuditPage />} />
            </Route>
          </Route>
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
              <Route path="support" element={<SupportPage />} />
              <Route path="support/:id" element={<SupportTicketPage />} />
              <Route path="support-access" element={<SupportAccessPage />} />
              <Route path="subscription" element={<SubscriptionPage />} />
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
