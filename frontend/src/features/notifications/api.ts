import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, qs, tenantPath } from '@/lib/api'
import type { Page } from '@/lib/types'
import { useSlug } from '@/layout/AppLayout'

export type AppNotification = {
  id: string; type: string; title: string; body: string; target_type: string; target_id: string | null
  target_label: string; actor_name: string; is_read: boolean; read_at: string | null; created_at: string
}
export type Preference = { type: string; label: string; email_enabled: boolean }
export type ReminderRule = { key: string; label: string; mode: 'due_soon' | 'overdue'; enabled: boolean; days: number }

/** Where a notification should open, relative to the workspace. Unknown targets fall back to the notifications page. */
export function notificationPath(n: Pick<AppNotification, 'target_type' | 'target_id'>): string {
  if (!n.target_id) return 'notifications'
  switch (n.target_type) {
    case 'complaint': return `complaints/${n.target_id}`
    case 'eight_d_report': return `eight-d/${n.target_id}`
    case 'task': return 'tasks'
    default: return 'notifications'
  }
}

/** Unread badge. Polls (no websockets in the MVP) and stops while the tab is hidden. */
export function useUnreadCount() {
  const slug = useSlug()
  return useQuery({
    queryKey: [slug, 'notifications', 'unread'], refetchInterval: 30_000, refetchIntervalInBackground: false,
    queryFn: async () => (await api<{ unread: number }>(tenantPath(slug, 'notifications/unread-count/'))).unread,
  })
}

export function useNotifications(params: { unread?: boolean; page?: number; page_size?: number } = {}, enabled = true) {
  const slug = useSlug()
  return useQuery({
    queryKey: [slug, 'notifications', 'list', params], enabled,
    queryFn: () => api<Page<AppNotification>>(tenantPath(slug, `notifications/${qs({ unread: params.unread ? 1 : '', page: params.page ?? 1, page_size: params.page_size ?? 20 })}`)),
  })
}

export function useNotificationActions() {
  const slug = useSlug()
  const qc = useQueryClient()
  const refresh = () => qc.invalidateQueries({ queryKey: [slug, 'notifications'] })
  const markRead = useMutation({ mutationFn: (id: string) => api(tenantPath(slug, `notifications/${id}/read/`), { method: 'POST' }), onSuccess: refresh })
  const markAll = useMutation({
    mutationFn: () => api<{ updated: number }>(tenantPath(slug, 'notifications/read-all/'), { method: 'POST' }),
    onSuccess: refresh, onError: (e: Error) => toast.error(e.message),
  })
  return { markRead, markAll }
}

export function usePreferences() {
  const slug = useSlug()
  return useQuery({ queryKey: [slug, 'notification-preferences'], queryFn: () => api<Preference[]>(tenantPath(slug, 'notification-preferences/')) })
}

export function useSavePreference() {
  const slug = useSlug()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (p: { type: string; email_enabled: boolean }) =>
      api<Preference[]>(tenantPath(slug, 'notification-preferences/'), { method: 'PUT', body: { preferences: [p] } }),
    // optimistic: the switch flips instantly, and rolls back if the request fails
    onMutate: async (p) => {
      const key = [slug, 'notification-preferences']
      await qc.cancelQueries({ queryKey: key })
      const before = qc.getQueryData<Preference[]>(key)
      qc.setQueryData<Preference[]>(key, (cur) => cur?.map((x) => (x.type === p.type ? { ...x, email_enabled: p.email_enabled } : x)))
      return { before }
    },
    onError: (e: Error, _p, ctx) => { qc.setQueryData([slug, 'notification-preferences'], ctx?.before); toast.error(e.message) },
    onSuccess: (data) => qc.setQueryData([slug, 'notification-preferences'], data),
  })
}

export function useReminderRules() {
  const slug = useSlug()
  return useQuery({ queryKey: [slug, 'reminder-rules'], queryFn: () => api<ReminderRule[]>(tenantPath(slug, 'reminder-rules/')) })
}

export function useSaveRule() {
  const slug = useSlug()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (r: { key: string; enabled?: boolean; days?: number }) => api<ReminderRule>(tenantPath(slug, `reminder-rules/${r.key}/`), { method: 'PATCH', body: { enabled: r.enabled, days: r.days } }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: [slug, 'reminder-rules'] }); toast.success('Reminder rule saved') },
  })
}
