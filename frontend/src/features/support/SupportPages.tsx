import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { LifeBuoy, Plus, Search } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { Card, CardHeading, PageTitle } from '@/components/kit/card'
import { EmptyPanel, ErrorPanel, ListSkeleton, Notice, Skeleton } from '@/components/kit/feedback'
import { FormField, SelectInput, TextArea, TextInput } from '@/components/kit/inputs'
import { Drawer, Modal } from '@/components/kit/overlay'
import { Pager, Table, Td, Th } from '@/components/kit/table'
import { api, ApiError, qs, tenantPath, upload } from '@/lib/api'
import { dateTime, shortDate, timeAgo } from '@/lib/format'
import type { Page } from '@/lib/types'
import { RequirePermission, useCan } from '@/features/auth/auth'
import { CATEGORY_NAME, TICKET_CATEGORIES, TICKET_PRIORITIES, TICKET_STATUSES } from '@/features/platform/api'
import type { Ticket } from '@/features/platform/api'
import { Field, StatusChip, useUrlFilters } from '@/features/platform/ui'
import { useSlug } from '@/layout/AppLayout'
import { MessageList, ReplyBox, toForm } from './Thread'

export function SupportPage() {
  return <RequirePermission permission="support.create"><TicketList /></RequirePermission>
}

function TicketList() {
  const slug = useSlug()
  const f = useUrlFilters()
  const [creating, setCreating] = useState(false)
  const query = qs({ search: f.get('q'), status: f.get('status'), page: f.page > 1 ? f.page : '', ordering: '-last_activity_at' })
  const q = useQuery({ queryKey: [slug, 'tickets', query], queryFn: () => api<Page<Ticket>>(tenantPath(slug, `support/tickets/${query}`)), placeholderData: (p) => p })
  return (
    <>
      <PageTitle title="Support" subtitle="Ask the platform team for help. Replies appear here and by email." actions={<Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" />New ticket</Button>} />
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 p-4">
          <div className="min-w-56 flex-1"><TextInput aria-label="Search tickets" icon={<Search className="h-4 w-4" />} placeholder="Search by number or subject…" value={f.get('q')} onChange={(e) => f.set({ q: e.target.value })} /></div>
          <div className="w-48"><SelectInput aria-label="Status" value={f.get('status')} onChange={(e) => f.set({ status: e.target.value })}><option value="">Any status</option>{TICKET_STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</SelectInput></div>
        </div>
        {q.isLoading ? <ListSkeleton /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.data!.results.length === 0 ? (
          <EmptyPanel icon={<LifeBuoy className="h-6 w-6" />} title={f.get('q') || f.get('status') ? 'No tickets match' : 'No tickets yet'} hint="Open a ticket for a question, a problem or a request." action={<Button onClick={() => setCreating(true)}>New ticket</Button>} />
        ) : (
          <>
            <Table>
              <thead><tr><Th>Ticket</Th><Th>Status</Th><Th>Priority</Th><Th>Opened by</Th><Th>Last activity</Th></tr></thead>
              <tbody>{q.data!.results.map((t) => (
                <tr key={t.id} className="hover:bg-slate-50/60">
                  <Td><Link className="font-medium text-slate-900 hover:text-indigo-700" to={`/${slug}/support/${t.id}`}>{t.subject}</Link><span className="block text-xs text-slate-400">{t.number}</span></Td>
                  <Td><StatusChip value={t.status} /></Td><Td><StatusChip value={t.priority} /></Td><Td>{t.created_by_name}</Td>
                  <Td className="whitespace-nowrap text-xs" title={dateTime(t.last_activity_at)}>{timeAgo(t.last_activity_at)}</Td>
                </tr>))}</tbody>
            </Table>
            <Pager page={f.page} count={q.data!.count} noun="ticket" onPage={(p) => f.set({ page: String(p) })} />
          </>
        )}
      </Card>
      {creating && <NewTicketDrawer slug={slug} onClose={() => setCreating(false)} />}
    </>
  )
}

function NewTicketDrawer({ slug, onClose }: { slug: string; onClose: () => void }) {
  const qc = useQueryClient()
  const [v, setV] = useState({ subject: '', description: '', category: 'question', priority: 'normal' })
  const [files, setFiles] = useState<File[]>([])
  const [errors, setErrors] = useState<Record<string, string>>({})
  const m = useMutation({
    mutationFn: () => upload<Ticket>(tenantPath(slug, 'support/tickets/'), toForm(v, files)),
    onSuccess: () => { toast.success('Ticket opened'); qc.invalidateQueries({ queryKey: [slug, 'tickets'] }); onClose() },
    onError: (e) => setErrors(e instanceof ApiError ? e.fieldErrors : {}),
  })
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setV({ ...v, [k]: e.target.value })
  return (
    <Drawer open onOpenChange={(o) => !o && onClose()} title="New support ticket" description="Tell us what you need. Include steps and record numbers if it’s a problem."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="ticket-form" loading={m.isPending}>Open ticket</Button></>}>
      <form id="ticket-form" className="space-y-4" onSubmit={(e) => { e.preventDefault(); setErrors({}); m.mutate() }}>
        <FormField label="Subject" htmlFor="tk-subject" error={errors.subject}><TextInput id="tk-subject" maxLength={200} value={v.subject} onChange={set('subject')} required /></FormField>
        <div className="grid grid-cols-2 gap-3">
          <FormField label="Category" htmlFor="tk-cat" error={errors.category}><SelectInput id="tk-cat" value={v.category} onChange={set('category')}>{TICKET_CATEGORIES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</SelectInput></FormField>
          <FormField label="Priority" htmlFor="tk-pri" error={errors.priority}><SelectInput id="tk-pri" value={v.priority} onChange={set('priority')}>{TICKET_PRIORITIES.map((p) => <option key={p} value={p}>{p[0].toUpperCase() + p.slice(1)}</option>)}</SelectInput></FormField>
        </div>
        <FormField label="Description" htmlFor="tk-desc" error={errors.description}><TextArea id="tk-desc" className="min-h-40" value={v.description} onChange={set('description')} required /></FormField>
        <FormField label="Attachments" htmlFor="tk-files" optional hint="Up to 5 files."><input id="tk-files" type="file" multiple className="block w-full text-sm text-slate-600 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-100 file:px-3 file:py-2 file:text-sm file:font-medium" onChange={(e) => setFiles(Array.from(e.target.files ?? []).slice(0, 5))} /></FormField>
        {m.error && !Object.keys(errors).length && <Notice>{m.error.message}</Notice>}
      </form>
    </Drawer>
  )
}

export function SupportTicketPage() {
  return <RequirePermission permission="support.create"><TicketView /></RequirePermission>
}

function TicketView() {
  const slug = useSlug()
  const { id } = useParams()
  const can = useCan()
  const qc = useQueryClient()
  const [grantOpen, setGrantOpen] = useState(false)
  const [hours, setHours] = useState('24')
  const base = `support/tickets/${id}/`
  const key = [slug, 'ticket', id]
  const q = useQuery({ queryKey: key, queryFn: () => api<Ticket>(tenantPath(slug, base)) })
  const refresh = () => { qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: [slug, 'tickets'] }) }
  const reply = useMutation({ mutationFn: (d: { body: string; files: File[] }) => upload(tenantPath(slug, `${base}reply/`), toForm({ body: d.body }, d.files)), onSuccess: refresh })
  const close = useMutation({ mutationFn: () => api(tenantPath(slug, `${base}close/`), { method: 'POST' }), onSuccess: () => { toast.success('Ticket closed'); refresh() }, onError: (e: Error) => toast.error(e.message) })
  const grant = useMutation({
    mutationFn: () => api(tenantPath(slug, `${base}grant-access/`), { method: 'POST', body: { duration_hours: Number(hours) } }),
    onSuccess: () => { toast.success('Access granted to the support agent'); setGrantOpen(false); qc.invalidateQueries({ queryKey: [slug, 'support-access'] }) },
  })
  if (q.isLoading) return <div className="space-y-4"><Skeleton className="h-10 w-80" /><Skeleton className="h-72 w-full rounded-2xl" /></div>
  if (q.isError) return <Card><ErrorPanel error={q.error} onRetry={() => q.refetch()} /></Card>
  const t = q.data!
  const closed = t.status === 'closed'
  return (
    <>
      <PageTitle title={t.subject} subtitle={<><Link className="text-indigo-600 hover:text-indigo-800" to={`/${slug}/support`}>Support</Link> · {t.number}</>}
        actions={<>{can('support_access.manage') && !closed && t.assigned_agent_name && <Button variant="secondary" onClick={() => setGrantOpen(true)}>Let support view our data</Button>}{!closed && <Button variant="secondary" loading={close.isPending} onClick={() => close.mutate()}>Close ticket</Button>}</>} />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_280px]">
        <div className="space-y-5">
          <MessageList messages={t.messages ?? []} attachmentUrl={(aid) => tenantPath(slug, `${base}attachments/${aid}/`)} />
          {closed ? <Notice tone="info">This ticket is closed. Open a new ticket if you need more help.</Notice> : (
            <Card className="p-5"><ReplyBox sending={reply.isPending} error={reply.error?.message} onSend={(d, resetBox) => reply.mutate(d, { onSuccess: () => { resetBox(); toast.success('Reply sent') } })} /></Card>
          )}
        </div>
        <Card className="h-fit">
          <CardHeading title="Details" />
          <dl className="space-y-4 p-5">
            <Field label="Status"><StatusChip value={t.status} /></Field>
            <Field label="Priority"><StatusChip value={t.priority} /></Field>
            <Field label="Category">{CATEGORY_NAME[t.category] ?? t.category}</Field>
            <Field label="Handled by">{t.assigned_agent_name || 'Not assigned yet'}</Field>
            <Field label="Opened by">{t.created_by_name}</Field>
            <Field label="Opened">{shortDate(t.created_at)}</Field>
            {t.related_label && <Field label="Related record">{t.related_label}</Field>}
          </dl>
        </Card>
      </div>
      <Modal open={grantOpen} onOpenChange={setGrantOpen} title="Let support view our data?" description="The agent gets read-only access to complaint and 8D headers for a limited time. Every view is recorded in your audit log, and you can revoke it any time under Support access."
        footer={<><Button variant="secondary" onClick={() => setGrantOpen(false)}>Cancel</Button><Button loading={grant.isPending} onClick={() => grant.mutate()}>Grant access</Button></>}>
        <FormField label="For how many hours?" htmlFor="gr-h" hint="Up to 24."><TextInput id="gr-h" type="number" min={1} max={24} value={hours} onChange={(e) => setHours(e.target.value)} /></FormField>
        {grant.error && <div className="mt-3"><Notice>{grant.error.message}</Notice></div>}
      </Modal>
    </>
  )
}
