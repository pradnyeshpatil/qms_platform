import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye, ShieldQuestion } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { Card, PageTitle } from '@/components/kit/card'
import { EmptyPanel, ErrorPanel, ListSkeleton, Notice } from '@/components/kit/feedback'
import { FormField, SelectInput } from '@/components/kit/inputs'
import { Chip } from '@/components/kit/pills'
import { Drawer, Modal } from '@/components/kit/overlay'
import { Segmented } from '@/components/kit/segmented'
import { Pager, Table, Td, Th } from '@/components/kit/table'
import { api, qs } from '@/lib/api'
import { dateTime, shortDate } from '@/lib/format'
import type { Page } from '@/lib/types'
import { platformPath, useStaffCan } from './api'
import type { CompanyRow, Grant } from './api'
import { RequireStaffPermission } from './PlatformLayout'
import { RequestAccessModal } from './SupportPages'
import { Field, StatusChip, useUrlFilters } from './ui'

export function GrantsPage() {
  return <RequireStaffPermission permission="grants.request"><Grants /></RequireStaffPermission>
}

function Grants() {
  const can = useStaffCan()
  const qc = useQueryClient()
  const f = useUrlFilters()
  const [pick, setPick] = useState<'request' | 'emergency' | null>(null)
  const [company, setCompany] = useState<CompanyRow | null>(null)
  const [choosing, setChoosing] = useState(false)
  const query = qs({ page: f.page > 1 ? f.page : '', ordering: '-requested_at', emergency: f.get('view') === 'emergency' ? 'true' : '' })
  const q = useQuery({ queryKey: ['platform', 'grants', query], queryFn: () => api<Page<Grant>>(platformPath(`access-grants/${query || '?'}`)), placeholderData: (p) => p })
  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'revoke' | 'review' }) => api(platformPath(`access-grants/${id}/${action}/`), { method: 'POST' }),
    onSuccess: (_d, v) => { toast.success(v.action === 'revoke' ? 'Access revoked' : 'Marked as reviewed'); qc.invalidateQueries({ queryKey: ['platform'] }) },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <>
      <PageTitle title="Access grants" subtitle="Read-only, time-limited access to a company’s data. Every view is written to both audit logs."
        actions={<><Button variant="secondary" onClick={() => { setPick('request'); setChoosing(true) }}>Request access</Button>{can('grants.emergency') && <Button variant="danger-soft" onClick={() => { setPick('emergency'); setChoosing(true) }}>Emergency access</Button>}</>} />
      <div className="mb-4"><Segmented label="Show" value={f.get('view') || 'all'} onChange={(v) => f.set({ view: v === 'all' ? '' : v })} options={[{ value: 'all', label: 'All grants' }, { value: 'emergency', label: 'Emergency only' }]} /></div>
      <Card className="overflow-hidden">
        {q.isLoading ? <ListSkeleton /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.data!.results.length === 0 ? <EmptyPanel icon={<ShieldQuestion className="h-6 w-6" />} title="No access grants" hint="Request access from a support ticket or here." /> : (
          <>
            <Table>
              <thead><tr><Th>Company</Th><Th>Agent</Th><Th>Status</Th><Th>Reason</Th><Th>Expires</Th><Th>Views</Th><Th><span className="sr-only">Actions</span></Th></tr></thead>
              <tbody>{q.data!.results.map((g) => (
                <tr key={g.id}>
                  <Td><span className="font-medium text-slate-900">{g.company_name}</span>{g.ticket_number && <span className="block text-xs text-slate-400">{g.ticket_number}</span>}</Td>
                  <Td>{g.staff_name}</Td>
                  <Td><div className="flex flex-wrap gap-1"><StatusChip value={g.status} />{g.emergency && <Chip tone={g.reviewed_at ? 'slate' : 'rose'}>{g.reviewed_at ? 'Emergency, reviewed' : 'Emergency, needs review'}</Chip>}</div></Td>
                  <Td className="max-w-xs truncate" title={g.reason}>{g.reason}</Td>
                  <Td className="whitespace-nowrap text-xs">{g.expires_at ? dateTime(g.expires_at) : '—'}</Td>
                  <Td className="tabular-nums">{g.access_count}</Td>
                  <Td className="space-x-2 whitespace-nowrap text-right">
                    {g.status === 'active' && can('grants.access') && <Link to={`/platform/company-data/${g.company_id}`} className="inline-flex items-center gap-1 text-sm font-medium text-indigo-600 hover:text-indigo-800"><Eye className="h-4 w-4" aria-hidden />View data</Link>}
                    {g.emergency && !g.reviewed_at && can('grants.emergency') && <Button size="sm" variant="secondary" loading={act.isPending && act.variables?.id === g.id && act.variables.action === 'review'} onClick={() => act.mutate({ id: g.id, action: 'review' })}>Mark reviewed</Button>}
                    {['active', 'pending'].includes(g.status) && <Button size="sm" variant="danger-soft" onClick={() => act.mutate({ id: g.id, action: 'revoke' })}>Revoke</Button>}
                  </Td>
                </tr>))}</tbody>
            </Table>
            <Pager page={f.page} count={q.data!.count} noun="grant" onPage={(p) => f.set({ page: String(p) })} />
          </>
        )}
      </Card>
      {choosing && <CompanyPicker onClose={() => { setChoosing(false); setPick(null) }} onPick={(c) => { setChoosing(false); setCompany(c) }} />}
      {company && pick && <RequestAccessModal companyId={company.id} companyName={company.name} emergency={pick === 'emergency'} onClose={() => { setCompany(null); setPick(null) }} />}
    </>
  )
}

function CompanyPicker({ onClose, onPick }: { onClose: () => void; onPick: (c: CompanyRow) => void }) {
  const q = useQuery({ queryKey: ['platform', 'company-pick'], queryFn: () => api<Page<CompanyRow>>(platformPath('companies/?ordering=name')) })
  const [id, setId] = useState('')
  const list = q.data?.results ?? []
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title="Which company?" footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!id} onClick={() => onPick(list.find((c) => c.id === id)!)}>Continue</Button></>}>
      <FormField label="Company" htmlFor="cp-company" hint={q.data && q.data.count > list.length ? 'Showing the first page. Open the company from the Companies list to pick others.' : undefined}>
        <SelectInput id="cp-company" value={id} onChange={(e) => setId(e.target.value)}><option value="">Select…</option>{list.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</SelectInput>
      </FormField>
      {q.isError && <Notice>{q.error.message}</Notice>}
    </Modal>
  )
}

type Row = { id: string; number: string; title: string; status: string; [k: string]: unknown }

/** What an agent can read under an active grant. Header data only; nothing here is editable. */
export function CompanyDataPage() {
  return <RequireStaffPermission permission="grants.access"><CompanyData /></RequireStaffPermission>
}

function CompanyData() {
  const { companyId } = useParams()
  const [kind, setKind] = useState<'complaints' | 'eight-d-reports'>('complaints')
  const [open, setOpen] = useState<string | null>(null)
  const list = useQuery({ queryKey: ['platform', 'data', companyId, kind], queryFn: () => api<Page<Row>>(platformPath(`company-data/${companyId}/${kind}/`)) })
  const detail = useQuery({ queryKey: ['platform', 'data', companyId, kind, open], queryFn: () => api<Record<string, unknown>>(platformPath(`company-data/${companyId}/${kind}/${open}/`)), enabled: !!open })
  return (
    <>
      <PageTitle title="Company data" subtitle={<><Link className="text-indigo-600 hover:text-indigo-800" to="/platform/grants">Access grants</Link> · Read-only. Each view is logged in the company’s audit log.</>} />
      <div className="mb-4"><Segmented label="Record type" value={kind} onChange={(k) => { setKind(k); setOpen(null) }} options={[{ value: 'complaints', label: 'Complaints' }, { value: 'eight-d-reports', label: '8D reports' }]} /></div>
      <Card className="overflow-hidden">
        {list.isLoading ? <ListSkeleton /> : list.isError ? <ErrorPanel error={list.error} onRetry={() => list.refetch()} /> : list.data!.results.length === 0 ? <EmptyPanel title="Nothing to show" /> : (
          <Table>
            <thead><tr><Th>Number</Th><Th>Title</Th><Th>Status</Th><Th>Created</Th></tr></thead>
            <tbody>{list.data!.results.map((r) => (
              <tr key={r.id} className="cursor-pointer hover:bg-slate-50/60" onClick={() => setOpen(r.id)}>
                <Td><button type="button" className="font-medium text-indigo-600 hover:text-indigo-800" onClick={() => setOpen(r.id)}>{r.number}</button></Td>
                <Td>{r.title}</Td><Td><StatusChip value={r.status} /></Td><Td>{shortDate(String(r.created_at))}</Td>
              </tr>))}</tbody>
          </Table>
        )}
      </Card>
      {open && (
        <Drawer open onOpenChange={(o) => !o && setOpen(null)} title="Record details" description="Header data only. Attachments and comments are not shared.">
          {detail.isLoading ? <ListSkeleton rows={3} /> : detail.isError ? <ErrorPanel error={detail.error} /> : (
            <dl className="space-y-4">{Object.entries(detail.data!).filter(([k]) => k !== 'id').map(([k, v]) => <Field key={k} label={k.replace(/_/g, ' ')}><span className="break-words whitespace-pre-wrap">{v === null || v === '' ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v)}</span></Field>)}</dl>
          )}
        </Drawer>
      )}
    </>
  )
}
