import { useQuery } from '@tanstack/react-query'
import { api, ApiError } from '@/lib/api'

export const platformPath = (p: string) => `/api/v1/platform/${p}`

export type Staff = {
  id: string; email: string; first_name: string; last_name: string
  role: 'superadmin' | 'support_agent' | 'billing' | 'read_only_analytics'
  is_active: boolean; mfa_enrolled: boolean; allowed_ips: string[]; permissions: string[]; created_at: string
}
export const ROLE_LABEL: Record<Staff['role'], string> = {
  superadmin: 'Superadmin', support_agent: 'Support agent', billing: 'Billing', read_only_analytics: 'Read-only analytics',
}

export const STAFF_KEY = ['platform', 'me']

/** The signed-in platform staff member, or null when signed out. A tenant session counts as signed out here. */
export function useStaff() {
  return useQuery({
    queryKey: STAFF_KEY,
    queryFn: async () => {
      try {
        return await api<Staff>(platformPath('auth/me/'))
      } catch (e) {
        if (e instanceof ApiError && [401, 403, 404].includes(e.status)) return null
        throw e
      }
    },
    staleTime: 60_000,
    retry: false,
  })
}

/** UI convenience only: the API enforces every permission. */
export function useStaffCan() {
  const { data } = useStaff()
  const set = new Set(data?.permissions ?? [])
  return (code: string) => set.has(code)
}

// --- shared shapes -------------------------------------------------------------------------------------------

export type CompanyRow = {
  id: string; name: string; slug: string; status: string; country: string; timezone: string
  trial_ends_at: string | null; created_at: string; plan: string | null; subscription_status: string | null; member_count: number
}
export type Plan = {
  id: string; code: string; name: string; description: string; price: string; currency: string; interval: 'month' | 'year'
  limits: Record<string, number>; features: Record<string, boolean>; is_active: boolean; sort_order: number
}
export type SubscriptionStatus = 'trialing' | 'active' | 'past_due' | 'cancelled' | 'expired'
export const SUBSCRIPTION_STATUSES: SubscriptionStatus[] = ['trialing', 'active', 'past_due', 'cancelled', 'expired']
export type Subscription = {
  id: string; plan: Plan; status: SubscriptionStatus; effective_status: SubscriptionStatus; read_only_mode: boolean
  in_grace_period: boolean; started_at: string | null; trial_ends_at: string | null; current_period_end: string | null
  grace_days: number | null; limits: Record<string, number>; features: Record<string, boolean>; notes: string
}
export type PlatformSubscription = Subscription & {
  company_id: string; company_name: string; company_slug: string; overrides: { limits?: Record<string, number>; features?: Record<string, boolean> }
  billing_provider: string; external_customer_id: string; ended_at: string | null; created_at: string; updated_at: string
}
export type SubscriptionEvent = { id: string; type: string; actor_name: string; data: Record<string, unknown>; note: string; created_at: string }

export type GrantStatus = string
export type Grant = {
  id: string; company_id: string; company_name: string; staff_id: string; staff_name: string; reason: string; scope: string
  status: GrantStatus; ticket_number: string | null; requested_at: string; duration_hours: number; approved_at: string | null
  approved_by_name: string | null; approval_kind: string; expires_at: string | null; denied_at: string | null
  revoked_at: string | null; revoked_by_name?: string | null; emergency: boolean; reviewed_at: string | null
  access_count: number; last_accessed_at: string | null
}

export const TICKET_STATUSES = [
  ['open', 'Open'], ['in_progress', 'In progress'], ['waiting_customer', 'Waiting for customer'],
  ['waiting_support', 'Waiting for support'], ['resolved', 'Resolved'], ['closed', 'Closed'],
] as const
export const TICKET_STATUS_LABEL: Record<string, string> = Object.fromEntries(TICKET_STATUSES)
export const TICKET_PRIORITIES = ['low', 'normal', 'high', 'urgent'] as const
export const TICKET_CATEGORIES = [
  ['question', 'Question'], ['problem', 'Problem'], ['account', 'Account'], ['billing', 'Billing'],
  ['feature_request', 'Feature request'], ['other', 'Other'],
] as const
export const CATEGORY_NAME: Record<string, string> = Object.fromEntries(TICKET_CATEGORIES)

export type TicketAttachment = { id: string; original_name: string; content_type: string; size: number; created_at: string }
export type TicketMessage = {
  id: string; author_name: string; is_staff_message: boolean; body: string; created_at: string
  attachments: TicketAttachment[]; visibility?: 'public' | 'internal'
}
export type Ticket = {
  id: string; number: string; subject: string; category: string; priority: string; status: string
  created_by_name: string; assigned_agent_name: string; related_target_type: string; related_target_id: string | null
  related_label: string; created_at: string; updated_at: string; last_activity_at: string; resolved_at: string | null; closed_at: string | null
  messages?: TicketMessage[]
}
export type PlatformTicket = Ticket & {
  company_id: string; company_name: string; company_slug: string; assigned_agent: string | null; escalated_at: string | null
}
export const LIMIT_LABEL: Record<string, string> = {
  storage_gb: 'Storage (GB)', max_file_mb: 'Max file size (MB)', max_custom_fields: 'Custom fields', max_share_links: 'Active share links',
}
export const FEATURE_LABEL: Record<string, string> = { custom_fields: 'Custom fields', share_links: 'Customer share links' }
