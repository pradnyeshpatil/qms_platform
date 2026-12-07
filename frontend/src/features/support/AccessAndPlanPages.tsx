import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldQuestion } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { Card, CardHeading, PageTitle } from '@/components/kit/card'
import { EmptyPanel, ErrorPanel, ListSkeleton, Notice } from '@/components/kit/feedback'
import { Chip } from '@/components/kit/pills'
import { Segmented } from '@/components/kit/segmented'
import { Pager, Table, Td, Th } from '@/components/kit/table'
import { api, qs, tenantPath } from '@/lib/api'
import { dateTime, fileSize, shortDate } from '@/lib/format'
import type { Page } from '@/lib/types'
import { RequirePermission } from '@/features/auth/auth'
import { FEATURE_LABEL, LIMIT_LABEL } from '@/features/platform/api'
import type { Grant, Subscription } from '@/features/platform/api'
import { Field, money, StatusChip, useUrlFilters } from '@/features/platform/ui'
import { useSlug } from '@/layout/AppLayout'

export function SupportAccessPage() {
  return <RequirePermission permission="support_access.manage"><Access /></RequirePermission>
}

function Access() {
  const slug = useSlug()
  const qc = useQueryClient()
  const f = useUrlFilters()
  const query = qs({ page: f.page > 1 ? f.page : '', emergency: f.get('view') === 'emergency' ? 'true' : '' })
  const q = useQuery({ queryKey: [slug, 'support-access', query], queryFn: () => api<Page<Grant>>(tenantPath(slug, `support-access/${query || '?'}`)), placeholderData: (p) => p })
  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'approve' | 'deny' | 'revoke' }) => api(tenantPath(slug, `support-access/${id}/${action}/`), { method: 'POST' }),
    onSuccess: (_d, v) => { toast.success({ approve: 'Access approved', deny: 'Request denied', revoke: 'Access revoked' }[v.action]); qc.invalidateQueries({ queryKey: [slug, 'support-access'] }) },
    onError: (e: Error) => toast.error(e.message),
  })
  const pending = (q.data?.results ?? []).filter((g) => g.status === 'pending').length
  const busy = (id: string, a: string) => act.isPending && act.variables?.id === id && act.variables.action === a
  return (
    <>
      <PageTitle title="Support access" subtitle="Platform staff can only see your data while you allow it. Access is read-only, time-limited and recorded in your audit log." />
      {pending > 0 && <div className="mb-5"><Notice tone="warning" title={`${pending} ${pending === 1 ? 'request is' : 'requests are'} waiting for your decision`} /></div>}
      <div className="mb-4"><Segmented label="Show" value={f.get('view') || 'all'} onChange={(v) => f.set({ view: v === 'all' ? '' : v })} options={[{ value: 'all', label: 'All' }, { value: 'emergency', label: 'Emergency only' }]} /></div>
      <Card className="overflow-hidden">
        {q.isLoading ? <ListSkeleton /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.data!.results.length === 0 ? <EmptyPanel icon={<ShieldQuestion className="h-6 w-6" />} title="No access requests" hint="If support ever needs to look at your data, the request shows up here." /> : (
          <>
            <Table>
              <thead><tr><Th>Agent</Th><Th>Status</Th><Th>Reason</Th><Th>Requested</Th><Th>Expires</Th><Th>Views</Th><Th><span className="sr-only">Actions</span></Th></tr></thead>
              <tbody>{q.data!.results.map((g) => (
                <tr key={g.id}>
                  <Td>{g.staff_name}{g.ticket_number && <span className="block text-xs text-slate-400">{g.ticket_number}</span>}</Td>
                  <Td><div className="flex flex-wrap gap-1"><StatusChip value={g.status} />{g.emergency && <Chip tone="rose">Emergency</Chip>}</div></Td>
                  <Td className="max-w-xs" title={g.reason}>{g.reason}</Td>
                  <Td className="whitespace-nowrap text-xs">{dateTime(g.requested_at)}</Td>
                  <Td className="whitespace-nowrap text-xs">{g.expires_at ? dateTime(g.expires_at) : '—'}</Td>
                  <Td className="tabular-nums">{g.access_count}</Td>
                  <Td className="space-x-2 whitespace-nowrap text-right">
                    {g.status === 'pending' && <><Button size="sm" loading={busy(g.id, 'approve')} onClick={() => act.mutate({ id: g.id, action: 'approve' })}>Approve</Button><Button size="sm" variant="secondary" loading={busy(g.id, 'deny')} onClick={() => act.mutate({ id: g.id, action: 'deny' })}>Deny</Button></>}
                    {g.status === 'active' && <Button size="sm" variant="danger-soft" loading={busy(g.id, 'revoke')} onClick={() => act.mutate({ id: g.id, action: 'revoke' })}>Revoke</Button>}
                  </Td>
                </tr>))}</tbody>
            </Table>
            <Pager page={f.page} count={q.data!.count} noun="request" onPage={(p) => f.set({ page: String(p) })} />
          </>
        )}
      </Card>
    </>
  )
}

export type MySubscription = Subscription & { usage: { storage_bytes: number; custom_fields: number; share_links: number } }

export const useMySubscription = (slug: string, enabled = true) =>
  useQuery({ queryKey: [slug, 'subscription'], queryFn: () => api<MySubscription>(tenantPath(slug, 'subscription/')), enabled, staleTime: 60_000 })

export function SubscriptionPage() {
  return <RequirePermission permission="settings.manage"><Plan /></RequirePermission>
}

function Meter({ label, used, limit, format = String }: { label: string; used: number; limit: number | undefined; format?: (n: number) => string }) {
  const pct = limit ? Math.min(100, (used / limit) * 100) : 0
  return (
    <div>
      <div className="mb-1 flex justify-between text-sm"><span className="text-slate-600">{label}</span><span className="tabular-nums text-slate-800">{format(used)} of {limit === undefined ? 'unlimited' : format(limit)}</span></div>
      {limit !== undefined && <div className="h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-label={label} aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}><div className={pct >= 90 ? 'h-full bg-rose-500' : pct >= 70 ? 'h-full bg-amber-500' : 'h-full bg-indigo-500'} style={{ width: `${pct}%` }} /></div>}
    </div>
  )
}

function Plan() {
  const slug = useSlug()
  const q = useMySubscription(slug)
  if (q.isLoading) return <ListSkeleton rows={4} />
  if (q.isError) return <Card><ErrorPanel error={q.error} onRetry={() => q.refetch()} /></Card>
  const s = q.data!
  const gb = (n: number) => fileSize(n)
  return (
    <>
      <PageTitle title="Plan and usage" subtitle="Your plan, its limits and what you have used. Plan changes are handled by the platform team." />
      {s.read_only_mode && <div className="mb-5"><Notice tone="warning" title="Your workspace is read-only">Your subscription has ended. You can still view and export everything, but changes are blocked until it is renewed. Contact support.</Notice></div>}
      {s.in_grace_period && <div className="mb-5"><Notice tone="info" title="Your subscription has ended">You can keep working for now, but the workspace becomes read-only after the grace period. Contact support to renew.</Notice></div>}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeading title="Subscription" />
          <dl className="grid grid-cols-2 gap-4 p-5">
            <Field label="Plan">{s.plan.name}</Field>
            <Field label="Status"><StatusChip value={s.effective_status} /></Field>
            <Field label="Price">{Number(s.plan.price) === 0 ? 'Free' : `${money(s.plan.price, s.plan.currency)} / ${s.plan.interval}`}</Field>
            {s.status === 'trialing' && <Field label="Trial ends">{shortDate(s.trial_ends_at)}</Field>}
            <Field label={s.status === 'cancelled' ? 'Access until' : 'Current period ends'}>{shortDate(s.current_period_end)}</Field>
          </dl>
        </Card>
        <Card>
          <CardHeading title="Usage" />
          <div className="space-y-4 p-5">
            <Meter label="Storage" used={s.usage.storage_bytes} limit={s.limits.storage_gb === undefined ? undefined : s.limits.storage_gb * 1024 ** 3} format={gb} />
            <Meter label="Custom fields" used={s.usage.custom_fields} limit={s.limits.max_custom_fields} />
            <Meter label="Active share links" used={s.usage.share_links} limit={s.limits.max_share_links} />
            {s.limits.max_file_mb !== undefined && <p className="text-sm text-slate-500">{LIMIT_LABEL.max_file_mb}: {s.limits.max_file_mb}</p>}
          </div>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeading title="Included features" />
          <ul className="grid gap-2 p-5 sm:grid-cols-2">{Object.entries(s.features).map(([k, v]) => <li key={k} className="flex items-center justify-between rounded-xl bg-slate-50 px-4 py-2.5 text-sm"><span className="text-slate-700">{FEATURE_LABEL[k] ?? k}</span><span className={v ? 'font-medium text-emerald-700' : 'text-slate-400'}>{v ? 'Included' : 'Not in your plan'}</span></li>)}</ul>
        </Card>
      </div>
    </>
  )
}
