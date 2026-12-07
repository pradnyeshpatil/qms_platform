import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { LifeBuoy, Search } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { Card, CardHeading, PageTitle } from '@/components/kit/card'
import { EmptyPanel, ErrorPanel, ListSkeleton, Notice, Skeleton } from '@/components/kit/feedback'
import { FormField, SelectInput, TextInput } from '@/components/kit/inputs'
import { Modal } from '@/components/kit/overlay'
import { Pager, Table, Td, Th } from '@/components/kit/table'
import { api, qs, upload } from '@/lib/api'
import { dateTime, shortDate, timeAgo } from '@/lib/format'
import type { Page } from '@/lib/types'
import { MessageList, ReplyBox, toForm } from '@/features/support/Thread'
import { CATEGORY_NAME, platformPath, TICKET_PRIORITIES, TICKET_STATUSES, useStaff, useStaffCan } from './api'
import type { Grant, PlatformTicket, Staff } from './api'
import { RequireStaffPermission } from './PlatformLayout'
import { Field, StatusChip, useUrlFilters } from './ui'

export function SupportInboxPage() {
  return <RequireStaffPermission permission="support.view"><Inbox /></RequireStaffPermission>
}

function Inbox() {
  const f = useUrlFilters()
  const view = f.get('view') || 'open'
  const query = qs({
    search: f.get('q'), status: f.get('status'), priority: f.get('priority'), page: f.page > 1 ? f.page : '',
    mine: view === 'mine', unassigned: view === 'unassigned', ordering: '-last_activity_at',
  })
  const q = useQuery({ queryKey: ['platform', 'tickets', query], queryFn: () => api<Page<PlatformTicket>>(platformPath(`support/tickets/${query}`)), placeholderData: (p) => p })
  const rows = (q.data?.results ?? []).filter((t) => view !== 'open' || !['resolved', 'closed'].includes(t.status) || !!f.get('status'))
  return (
    <>
      <PageTitle title="Support inbox" subtitle="Tickets from every company. Replies marked internal never reach the customer." />
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 p-4">
          <div className="w-44"><SelectInput aria-label="View" value={view} onChange={(e) => f.set({ view: e.target.value })}><option value="open">Open tickets</option><option value="unassigned">Unassigned</option><option value="mine">Assigned to me</option><option value="all">Everything</option></SelectInput></div>
          <div className="min-w-56 flex-1"><TextInput aria-label="Search tickets" icon={<Search className="h-4 w-4" />} placeholder="Search by number, subject or company…" value={f.get('q')} onChange={(e) => f.set({ q: e.target.value })} /></div>
          <div className="w-44"><SelectInput aria-label="Status" value={f.get('status')} onChange={(e) => f.set({ status: e.target.value })}><option value="">Any status</option>{TICKET_STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</SelectInput></div>
          <div className="w-36"><SelectInput aria-label="Priority" value={f.get('priority')} onChange={(e) => f.set({ priority: e.target.value })}><option value="">Any priority</option>{TICKET_PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}</SelectInput></div>
        </div>
        {q.isLoading ? <ListSkeleton /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : rows.length === 0 ? <EmptyPanel icon={<LifeBuoy className="h-6 w-6" />} title="No tickets here" hint="Nothing matches this view." /> : (
          <>
            <Table>
              <thead><tr><Th>Ticket</Th><Th>Company</Th><Th>Status</Th><Th>Priority</Th><Th>Assigned</Th><Th>Last activity</Th></tr></thead>
              <tbody>{rows.map((t) => (
                <tr key={t.id} className="hover:bg-slate-50/60">
                  <Td><Link className="font-medium text-slate-900 hover:text-indigo-700" to={`/platform/support/${t.id}`}>{t.subject}</Link><span className="block text-xs text-slate-400">{t.number}{t.escalated_at && <span className="ml-2 font-medium text-rose-600">Escalated</span>}</span></Td>
                  <Td>{t.company_name}</Td><Td><StatusChip value={t.status} /></Td><Td><StatusChip value={t.priority} /></Td>
                  <Td>{t.assigned_agent_name || <span className="text-slate-400">Unassigned</span>}</Td><Td className="whitespace-nowrap text-xs" title={dateTime(t.last_activity_at)}>{timeAgo(t.last_activity_at)}</Td>
                </tr>))}</tbody>
            </Table>
            <Pager page={f.page} count={q.data!.count} noun="ticket" onPage={(p) => f.set({ page: String(p) })} />
          </>
        )}
      </Card>
    </>
  )
}

export function PlatformTicketPage() {
  return <RequireStaffPermission permission="support.view"><TicketView /></RequireStaffPermission>
}

function TicketView() {
  const { id } = useParams()
  const can = useStaffCan()
  const { data: me } = useStaff()
  const qc = useQueryClient()
  const [grantOpen, setGrantOpen] = useState(false)
  const [escalate, setEscalate] = useState<string | null>(null)
  const key = ['platform', 'ticket', id]
  const q = useQuery({ queryKey: key, queryFn: () => api<PlatformTicket>(platformPath(`support/tickets/${id}/`)) })
  const staff = useQuery({ queryKey: ['platform', 'staff-pick'], queryFn: () => api<Page<Staff>>(platformPath('staff/')), enabled: can('staff.manage') })
  const refresh = () => { qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: ['platform', 'tickets'] }) }
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body: unknown }) => api(platformPath(`support/tickets/${id}/${path}/`), { method: 'POST', body }),
    onSuccess: () => { refresh(); setEscalate(null) }, onError: (e: Error) => toast.error(e.message),
  })
  const reply = useMutation({
    mutationFn: (d: { body: string; files: File[]; visibility: string }) => upload(platformPath(`support/tickets/${id}/reply/`), toForm({ body: d.body, visibility: d.visibility }, d.files)),
    onSuccess: refresh,
  })
  if (q.isLoading) return <div className="space-y-4"><Skeleton className="h-10 w-80" /><Skeleton className="h-72 w-full rounded-2xl" /></div>
  if (q.isError) return <Card><ErrorPanel error={q.error} onRetry={() => q.refetch()} /></Card>
  const t = q.data!
  const manage = can('support.manage')
  return (
    <>
      <PageTitle title={t.subject} subtitle={<><Link className="text-indigo-600 hover:text-indigo-800" to="/platform/support">Support inbox</Link> · {t.number} · <Link className="text-indigo-600 hover:text-indigo-800" to={`/platform/companies/${t.company_id}`}>{t.company_name}</Link></>}
        actions={<>
          {can('grants.request') && <Button variant="secondary" onClick={() => setGrantOpen(true)}>Request data access</Button>}
          {manage && !t.escalated_at && <Button variant="danger-soft" onClick={() => setEscalate('')}>Escalate</Button>}
        </>} />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="space-y-5">
          <MessageList messages={t.messages ?? []} attachmentUrl={(aid) => platformPath(`support/tickets/${id}/attachments/${aid}/`)} />
          {manage && <Card className="p-5"><ReplyBox allowInternal sending={reply.isPending} error={reply.error?.message} onSend={(d, resetBox) => reply.mutate(d, { onSuccess: () => { resetBox(); toast.success(d.visibility === 'internal' ? 'Note added' : 'Reply sent') } })} /></Card>}
        </div>
        <Card className="h-fit">
          <CardHeading title="Details" />
          <dl className="space-y-4 p-5">
            <Field label="Status">{manage ? <SelectInput aria-label="Status" value={t.status} onChange={(e) => act.mutate({ path: 'set-status', body: { status: e.target.value } })}>{TICKET_STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</SelectInput> : <StatusChip value={t.status} />}</Field>
            <Field label="Priority">{manage ? <SelectInput aria-label="Priority" value={t.priority} onChange={(e) => act.mutate({ path: 'set-priority', body: { priority: e.target.value } })}>{TICKET_PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}</SelectInput> : <StatusChip value={t.priority} />}</Field>
            <Field label="Assigned to">
              {manage ? (
                <div className="space-y-2">
                  <span>{t.assigned_agent_name || 'Unassigned'}</span>
                  <div className="flex flex-wrap gap-2">
                    {me && t.assigned_agent !== me.id && <Button size="sm" variant="secondary" onClick={() => act.mutate({ path: 'assign', body: { agent: me.id } })}>Assign to me</Button>}
                    {t.assigned_agent && <Button size="sm" variant="ghost" onClick={() => act.mutate({ path: 'assign', body: { agent: null } })}>Unassign</Button>}
                  </div>
                  {staff.data && <SelectInput aria-label="Assign to" value="" onChange={(e) => e.target.value && act.mutate({ path: 'assign', body: { agent: e.target.value } })}><option value="">Assign to…</option>{staff.data.results.filter((s) => s.is_active && s.permissions.includes('support.manage')).map((s) => <option key={s.id} value={s.id}>{`${s.first_name} ${s.last_name}`.trim() || s.email}</option>)}</SelectInput>}
                </div>
              ) : t.assigned_agent_name || 'Unassigned'}
            </Field>
            <Field label="Category">{CATEGORY_NAME[t.category] ?? t.category}</Field>
            <Field label="Opened by">{t.created_by_name || '—'}</Field>
            <Field label="Opened">{shortDate(t.created_at)}</Field>
            {t.related_label && <Field label="Related record">{t.related_label}</Field>}
            {t.escalated_at && <Field label="Escalated">{shortDate(t.escalated_at)}</Field>}
          </dl>
        </Card>
      </div>
      {grantOpen && <RequestAccessModal companyId={t.company_id} companyName={t.company_name} ticketId={t.id} onClose={() => setGrantOpen(false)} />}
      <Modal open={escalate !== null} onOpenChange={(o) => !o && setEscalate(null)} title="Escalate ticket" description="Flags it for a superadmin to look at." footer={<><Button variant="secondary" onClick={() => setEscalate(null)}>Cancel</Button><Button variant="danger" loading={act.isPending} onClick={() => act.mutate({ path: 'escalate', body: { reason: escalate } })}>Escalate</Button></>}>
        <FormField label="Reason" htmlFor="esc-reason" optional><TextInput id="esc-reason" value={escalate ?? ''} onChange={(e) => setEscalate(e.target.value)} /></FormField>
      </Modal>
    </>
  )
}

/** Ask the company for read-only access to its data. A ticket-linked request is approved automatically. */
export function RequestAccessModal({ companyId, companyName, ticketId, emergency, onClose }: { companyId: string; companyName: string; ticketId?: string; emergency?: boolean; onClose: () => void }) {
  const qc = useQueryClient()
  const [reason, setReason] = useState('')
  const [hours, setHours] = useState('4')
  const m = useMutation({
    mutationFn: () => api<Grant>(platformPath(emergency ? 'access-grants/emergency/' : 'access-grants/'), { method: 'POST', body: { company: companyId, reason, duration_hours: Number(hours), ...(ticketId ? { ticket: ticketId } : {}) } }),
    onSuccess: (g) => { toast.success(g.status === 'approved' ? 'Access granted' : 'Request sent to the company admins'); qc.invalidateQueries({ queryKey: ['platform', 'grants'] }); onClose() },
  })
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={emergency ? `Emergency access to ${companyName}` : `Request access to ${companyName}`} description={emergency ? 'Granted immediately, the company is told at once, and another superadmin must review it.' : 'Read-only, time limited. Every view is logged in the company’s own audit log.'}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="grant-form" variant={emergency ? 'danger' : 'primary'} loading={m.isPending}>{emergency ? 'Use emergency access' : 'Request access'}</Button></>}>
      <form id="grant-form" className="space-y-4" onSubmit={(e) => { e.preventDefault(); m.mutate() }}>
        <FormField label="Why do you need access?" htmlFor="gr-reason"><TextInput id="gr-reason" value={reason} onChange={(e) => setReason(e.target.value)} required /></FormField>
        <FormField label="Duration (hours)" htmlFor="gr-hours" hint="Up to 24."><TextInput id="gr-hours" type="number" min={1} max={24} value={hours} onChange={(e) => setHours(e.target.value)} required /></FormField>
        {m.error && <Notice>{m.error.message}</Notice>}
      </form>
    </Modal>
  )
}
