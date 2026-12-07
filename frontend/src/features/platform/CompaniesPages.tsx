import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, Search } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { Card, CardHeading, PageTitle } from '@/components/kit/card'
import { EmptyPanel, ErrorPanel, ListSkeleton, Notice, Skeleton } from '@/components/kit/feedback'
import { FormField, SelectInput, TextArea, TextInput } from '@/components/kit/inputs'
import { Modal } from '@/components/kit/overlay'
import { Pager, Table, Td, Th } from '@/components/kit/table'
import { api, qs } from '@/lib/api'
import { fileSize, shortDate } from '@/lib/format'
import type { Page } from '@/lib/types'
import { platformPath, useStaffCan } from './api'
import type { CompanyRow, PlatformSubscription } from './api'
import { RequireStaffPermission } from './PlatformLayout'
import { SubscriptionManager } from './SubscriptionManager'
import { Field, StatusChip, useUrlFilters } from './ui'

export function CompaniesPage() {
  return <RequireStaffPermission permission="companies.view"><CompaniesList /></RequireStaffPermission>
}

function CompaniesList() {
  const f = useUrlFilters()
  const query = qs({ search: f.get('q'), status: f.get('status'), page: f.page > 1 ? f.page : '' })
  const q = useQuery({ queryKey: ['platform', 'companies', query], queryFn: () => api<Page<CompanyRow>>(platformPath(`companies/${query || '?'}`)), placeholderData: (p) => p })
  return (
    <>
      <PageTitle title="Companies" subtitle="Profile and subscription metadata only. Complaint and 8D content stays private unless a customer grants access." />
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 p-4">
          <div className="min-w-56 flex-1"><TextInput aria-label="Search companies" icon={<Search className="h-4 w-4" />} placeholder="Search by name, workspace or email…" value={f.get('q')} onChange={(e) => f.set({ q: e.target.value })} /></div>
          <div className="w-44"><SelectInput aria-label="Status" value={f.get('status')} onChange={(e) => f.set({ status: e.target.value })}><option value="">All statuses</option><option value="active">Active</option><option value="suspended">Suspended</option></SelectInput></div>
        </div>
        {q.isLoading ? <ListSkeleton /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.data!.results.length === 0 ? (
          <EmptyPanel icon={<Building2 className="h-6 w-6" />} title="No companies match" hint="Try a different search or status." />
        ) : (
          <>
            <Table>
              <thead><tr><Th>Company</Th><Th>Status</Th><Th>Plan</Th><Th>Subscription</Th><Th>Members</Th><Th>Joined</Th></tr></thead>
              <tbody>{q.data!.results.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50/60">
                  <Td><Link className="font-medium text-slate-900 hover:text-indigo-700" to={`/platform/companies/${c.id}`}>{c.name}</Link><span className="block text-xs text-slate-400">{c.slug}</span></Td>
                  <Td><StatusChip value={c.status} /></Td>
                  <Td>{c.plan ?? '—'}</Td>
                  <Td><StatusChip value={c.subscription_status} /></Td>
                  <Td className="tabular-nums">{c.member_count}</Td>
                  <Td>{shortDate(c.created_at)}</Td>
                </tr>))}</tbody>
            </Table>
            <Pager page={f.page} count={q.data!.count} noun="company" onPage={(p) => f.set({ page: String(p) })} />
          </>
        )}
      </Card>
    </>
  )
}

type CompanyDetail = CompanyRow & {
  contact_email: string; phone: string; members_by_status: Record<string, number>
  usage: { storage_bytes: number; custom_fields: number; share_links: number; complaints: number; eight_d_reports: number; tickets: number }
  subscription: PlatformSubscription | null
}

export function CompanyDetailPage() {
  return <RequireStaffPermission permission="companies.view"><CompanyDetail /></RequireStaffPermission>
}

function CompanyDetail() {
  const { id } = useParams()
  const can = useStaffCan()
  const qc = useQueryClient()
  const [dialog, setDialog] = useState<'suspend' | 'activate' | null>(null)
  const [reason, setReason] = useState('')
  const key = ['platform', 'company', id]
  const q = useQuery({ queryKey: key, queryFn: () => api<CompanyDetail>(platformPath(`companies/${id}/`)) })
  const toggle = useMutation({
    mutationFn: (action: 'suspend' | 'activate') => api(platformPath(`companies/${id}/${action}/`), { method: 'POST', body: { reason } }),
    onSuccess: (_d, action) => { toast.success(action === 'suspend' ? 'Company suspended' : 'Company reactivated'); setDialog(null); setReason(''); qc.invalidateQueries({ queryKey: ['platform'] }) },
    onError: (e: Error) => toast.error(e.message),
  })
  if (q.isLoading) return <div className="space-y-4"><Skeleton className="h-10 w-72" /><Skeleton className="h-64 w-full rounded-2xl" /></div>
  if (q.isError) return <Card><ErrorPanel error={q.error} onRetry={() => q.refetch()} /></Card>
  const c = q.data!
  const suspended = c.status === 'suspended'
  return (
    <>
      <PageTitle
        title={c.name}
        subtitle={<><Link className="text-indigo-600 hover:text-indigo-800" to="/platform/companies">Companies</Link> · {c.slug}</>}
        actions={can('companies.manage') && (suspended
          ? <Button variant="secondary" onClick={() => setDialog('activate')}>Reactivate</Button>
          : <Button variant="danger-soft" onClick={() => setDialog('suspend')}>Suspend</Button>)}
      />
      {suspended && <div className="mb-5"><Notice tone="warning" title="This workspace is suspended">Nobody in the company can use it until it is reactivated.</Notice></div>}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeading title="Profile" />
          <dl className="grid grid-cols-2 gap-4 p-5">
            <Field label="Status"><StatusChip value={c.status} /></Field>
            <Field label="Joined">{shortDate(c.created_at)}</Field>
            <Field label="Contact email">{c.contact_email || '—'}</Field>
            <Field label="Phone">{c.phone || '—'}</Field>
            <Field label="Country">{c.country || '—'}</Field>
            <Field label="Time zone">{c.timezone || '—'}</Field>
          </dl>
        </Card>
        <Card>
          <CardHeading title="Usage" hint="Counts only. No record content." />
          <dl className="grid grid-cols-2 gap-4 p-5 sm:grid-cols-3">
            <Field label="Active members">{c.members_by_status.active ?? 0}</Field>
            <Field label="Complaints">{c.usage.complaints}</Field>
            <Field label="8D reports">{c.usage.eight_d_reports}</Field>
            <Field label="Tickets">{c.usage.tickets}</Field>
            <Field label="Storage">{fileSize(c.usage.storage_bytes)}</Field>
            <Field label="Custom fields">{c.usage.custom_fields}</Field>
            <Field label="Share links">{c.usage.share_links}</Field>
          </dl>
        </Card>
      </div>
      <div className="mt-5">
        {c.subscription ? <SubscriptionManager sub={c.subscription} onChanged={() => qc.invalidateQueries({ queryKey: ['platform'] })} /> : <Card><EmptyPanel title="No subscription on file" /></Card>}
      </div>
      <Modal
        open={dialog !== null} onOpenChange={(o) => !o && setDialog(null)}
        title={dialog === 'suspend' ? `Suspend ${c.name}?` : `Reactivate ${c.name}?`}
        description={dialog === 'suspend' ? 'The whole workspace is blocked. Nothing is deleted.' : 'The workspace returns to its trial or active state.'}
        footer={<><Button variant="secondary" onClick={() => setDialog(null)}>Cancel</Button><Button variant={dialog === 'suspend' ? 'danger' : 'primary'} loading={toggle.isPending} onClick={() => dialog && toggle.mutate(dialog)}>{dialog === 'suspend' ? 'Suspend' : 'Reactivate'}</Button></>}
      >
        <FormField label="Reason" htmlFor="creason" hint="Recorded in the platform audit log."><TextArea id="creason" className="min-h-24" value={reason} onChange={(e) => setReason(e.target.value)} /></FormField>
      </Modal>
    </>
  )
}

export function SubscriptionsPage() {
  return <RequireStaffPermission permission="subscriptions.view"><SubscriptionsList /></RequireStaffPermission>
}

function SubscriptionsList() {
  const f = useUrlFilters()
  const query = qs({ search: f.get('q'), status: f.get('status'), page: f.page > 1 ? f.page : '' })
  const q = useQuery({ queryKey: ['platform', 'subscriptions', query], queryFn: () => api<Page<PlatformSubscription>>(platformPath(`subscriptions/${query || '?'}`)), placeholderData: (p) => p })
  return (
    <>
      <PageTitle title="Subscriptions" subtitle="Plans are managed by hand for now. Open a company to change its plan, status or limits." />
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 p-4">
          <div className="min-w-56 flex-1"><TextInput aria-label="Search subscriptions" icon={<Search className="h-4 w-4" />} placeholder="Search by company…" value={f.get('q')} onChange={(e) => f.set({ q: e.target.value })} /></div>
          <div className="w-44"><SelectInput aria-label="Status" value={f.get('status')} onChange={(e) => f.set({ status: e.target.value })}><option value="">All statuses</option>{['trialing', 'active', 'past_due', 'cancelled', 'expired'].map((s) => <option key={s} value={s}>{s.replace('_', ' ')}</option>)}</SelectInput></div>
        </div>
        {q.isLoading ? <ListSkeleton /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.data!.results.length === 0 ? <EmptyPanel title="No subscriptions match" /> : (
          <>
            <Table>
              <thead><tr><Th>Company</Th><Th>Plan</Th><Th>Status</Th><Th>Trial ends</Th><Th>Period ends</Th><Th>Mode</Th></tr></thead>
              <tbody>{q.data!.results.map((s) => (
                <tr key={s.id} className="hover:bg-slate-50/60">
                  <Td><Link className="font-medium text-slate-900 hover:text-indigo-700" to={`/platform/companies/${s.company_id}`}>{s.company_name}</Link></Td>
                  <Td>{s.plan.name}</Td>
                  <Td><StatusChip value={s.effective_status} /></Td>
                  <Td>{shortDate(s.trial_ends_at)}</Td>
                  <Td>{shortDate(s.current_period_end)}</Td>
                  <Td>{s.read_only_mode ? <span className="text-rose-600">Read-only</span> : s.in_grace_period ? <span className="text-amber-600">Grace period</span> : 'Normal'}</Td>
                </tr>))}</tbody>
            </Table>
            <Pager page={f.page} count={q.data!.count} noun="subscription" onPage={(p) => f.set({ page: String(p) })} />
          </>
        )}
      </Card>
    </>
  )
}
