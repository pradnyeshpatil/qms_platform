import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Search, UserCog } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { Card, CardHeading, PageTitle } from '@/components/kit/card'
import { EmptyPanel, ErrorPanel, ListSkeleton, Notice } from '@/components/kit/feedback'
import { FormField, SelectInput, TextInput } from '@/components/kit/inputs'
import { Chip } from '@/components/kit/pills'
import { ConfirmDialog, Drawer } from '@/components/kit/overlay'
import { Pager, Table, Td, Th } from '@/components/kit/table'
import { api, ApiError, qs } from '@/lib/api'
import { dateTime, fileSize } from '@/lib/format'
import type { Page } from '@/lib/types'
import { platformPath, ROLE_LABEL, useStaff } from './api'
import type { Staff } from './api'
import { RequireStaffPermission } from './PlatformLayout'
import { money, useUrlFilters } from './ui'

type Overview = {
  companies: { total: number; by_status: Record<string, number> }
  growth: { month: string; new_companies: number }[]
  subscriptions: { by_status: Record<string, number>; monthly_recurring_revenue: string; trials_ending_7d: number }
  usage: { active_members: number; complaints: number; eight_d_reports: number; storage_bytes: number }
  support: { by_status: Record<string, number>; open: number; unassigned: number }
  pending_emergency_reviews: number
}

const Tile = ({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) => (
  <Card className="p-5"><p className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</p><p className="mt-1 text-[28px] font-semibold tabular-nums tracking-tight text-slate-900">{value}</p>{hint && <p className="text-xs text-slate-500">{hint}</p>}</Card>
)

export function AnalyticsPage() {
  return <RequireStaffPermission permission="analytics.view"><Analytics /></RequireStaffPermission>
}

function Analytics() {
  const q = useQuery({ queryKey: ['platform', 'analytics'], queryFn: () => api<Overview>(platformPath('analytics/overview/')) })
  if (q.isLoading) return <ListSkeleton rows={6} />
  if (q.isError) return <Card><ErrorPanel error={q.error} onRetry={() => q.refetch()} /></Card>
  const d = q.data!
  const maxGrowth = Math.max(1, ...d.growth.map((g) => g.new_companies))
  return (
    <>
      <PageTitle title="Analytics" subtitle="Platform-wide counts. No customer record content." />
      {d.pending_emergency_reviews > 0 && <div className="mb-5"><Notice tone="warning" title={`${d.pending_emergency_reviews} emergency access ${d.pending_emergency_reviews === 1 ? 'grant needs' : 'grants need'} review`}><Link className="font-medium underline" to="/platform/grants">Open access grants</Link></Notice></div>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Companies" value={d.companies.total} hint={Object.entries(d.companies.by_status).map(([k, v]) => `${v} ${k}`).join(' · ')} />
        <Tile label="Monthly revenue" value={money(d.subscriptions.monthly_recurring_revenue)} hint="Active and past-due plans" />
        <Tile label="Trials ending in 7 days" value={d.subscriptions.trials_ending_7d} />
        <Tile label="Open tickets" value={d.support.open} hint={`${d.support.unassigned} unassigned`} />
        <Tile label="Active members" value={d.usage.active_members} />
        <Tile label="Complaints" value={d.usage.complaints} />
        <Tile label="8D reports" value={d.usage.eight_d_reports} />
        <Tile label="Storage used" value={fileSize(d.usage.storage_bytes)} />
      </div>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeading title="New companies per month" hint="Last 12 months" />
          <div className="p-5">
            {d.growth.length === 0 ? <p className="text-sm text-slate-500">No sign-ups yet.</p> : (
              <ul className="space-y-2">{d.growth.map((g) => (
                <li key={g.month} className="flex items-center gap-3 text-sm"><span className="w-20 shrink-0 text-slate-500">{new Date(g.month).toLocaleDateString(undefined, { month: 'short', year: '2-digit' })}</span><span className="h-2.5 rounded-full bg-indigo-500" style={{ width: `${(g.new_companies / maxGrowth) * 100}%`, minWidth: 6 }} /><span className="tabular-nums text-slate-700">{g.new_companies}</span></li>))}</ul>
            )}
          </div>
        </Card>
        <Card>
          <CardHeading title="Subscriptions by status" />
          <dl className="space-y-2 p-5 text-sm">{Object.entries(d.subscriptions.by_status).map(([k, v]) => <div key={k} className="flex justify-between"><dt className="capitalize text-slate-500">{k.replace('_', ' ')}</dt><dd className="tabular-nums text-slate-800">{v}</dd></div>)}</dl>
        </Card>
      </div>
    </>
  )
}

type AuditRow = { id: string; actor_name: string; action: string; company_name: string | null; target_label: string; changes: Record<string, unknown>; ip_address: string | null; created_at: string }

export function PlatformAuditPage() {
  return <RequireStaffPermission permission="audit.view"><Audit /></RequireStaffPermission>
}

function Audit() {
  const f = useUrlFilters()
  const query = qs({ search: f.get('q'), page: f.page > 1 ? f.page : '' })
  const q = useQuery({ queryKey: ['platform', 'audit', query], queryFn: () => api<Page<AuditRow>>(platformPath(`audit-log/${query || '?'}`)), placeholderData: (p) => p })
  return (
    <>
      <PageTitle title="Audit log" subtitle="Everything platform staff do, kept permanently. Nobody can edit or delete it." />
      <Card className="overflow-hidden">
        <div className="border-b border-slate-100 p-4"><TextInput aria-label="Search the audit log" icon={<Search className="h-4 w-4" />} placeholder="Search by person, company or action…" value={f.get('q')} onChange={(e) => f.set({ q: e.target.value })} /></div>
        {q.isLoading ? <ListSkeleton /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.data!.results.length === 0 ? <EmptyPanel title="Nothing recorded" /> : (
          <>
            <Table>
              <thead><tr><Th>When</Th><Th>Who</Th><Th>Action</Th><Th>Company</Th><Th>Target</Th><Th>IP</Th></tr></thead>
              <tbody>{q.data!.results.map((r) => (
                <tr key={r.id}><Td className="whitespace-nowrap text-xs">{dateTime(r.created_at)}</Td><Td>{r.actor_name || 'System'}</Td><Td><span className="font-mono text-xs text-slate-800">{r.action}</span></Td><Td>{r.company_name ?? '—'}</Td><Td>{r.target_label || '—'}</Td><Td className="font-mono text-xs">{r.ip_address ?? '—'}</Td></tr>))}</tbody>
            </Table>
            <Pager page={f.page} count={q.data!.count} noun="entry" onPage={(p) => f.set({ page: String(p) })} />
          </>
        )}
      </Card>
    </>
  )
}

export function StaffPage() {
  return <RequireStaffPermission permission="staff.manage"><StaffList /></RequireStaffPermission>
}

function StaffList() {
  const qc = useQueryClient()
  const { data: me } = useStaff()
  const [creating, setCreating] = useState(false)
  const [resetting, setResetting] = useState<Staff | null>(null)
  const q = useQuery({ queryKey: ['platform', 'staff'], queryFn: () => api<Page<Staff>>(platformPath('staff/')) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['platform', 'staff'] })
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<Staff> }) => api(platformPath(`staff/${id}/`), { method: 'PATCH', body }),
    onSuccess: refresh, onError: (e: Error) => toast.error(e.message),
  })
  const reset = useMutation({
    mutationFn: (id: string) => api(platformPath(`staff/${id}/reset-mfa/`), { method: 'POST' }),
    onSuccess: () => { toast.success('MFA reset. They will enrol again at next sign-in.'); setResetting(null); refresh() },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <>
      <PageTitle title="Staff" subtitle="Platform team members. Everyone signs in with a password and an authenticator code." actions={<Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" />Add staff</Button>} />
      <Card className="overflow-hidden">
        {q.isLoading ? <ListSkeleton rows={3} /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.data!.results.length === 0 ? <EmptyPanel icon={<UserCog className="h-6 w-6" />} title="No staff" /> : (
          <Table>
            <thead><tr><Th>Person</Th><Th>Role</Th><Th>MFA</Th><Th>Status</Th><Th><span className="sr-only">Actions</span></Th></tr></thead>
            <tbody>{q.data!.results.map((s) => (
              <tr key={s.id}>
                <Td><span className="font-medium text-slate-900">{`${s.first_name} ${s.last_name}`.trim() || s.email}</span><span className="block text-xs text-slate-400">{s.email}</span></Td>
                <Td><div className="w-48"><SelectInput aria-label={`Role for ${s.email}`} value={s.role} disabled={s.id === me?.id} onChange={(e) => patch.mutate({ id: s.id, body: { role: e.target.value as Staff['role'] } })}>{Object.entries(ROLE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</SelectInput></div></Td>
                <Td>{s.mfa_enrolled ? <Chip tone="emerald">Enrolled</Chip> : <Chip tone="amber">Not enrolled</Chip>}</Td>
                <Td>{s.is_active ? <Chip tone="emerald">Active</Chip> : <Chip>Disabled</Chip>}</Td>
                <Td className="space-x-2 text-right whitespace-nowrap">
                  <Button size="sm" variant="secondary" onClick={() => setResetting(s)}>Reset MFA</Button>
                  {s.id !== me?.id && <Button size="sm" variant={s.is_active ? 'danger-soft' : 'secondary'} onClick={() => patch.mutate({ id: s.id, body: { is_active: !s.is_active } })}>{s.is_active ? 'Disable' : 'Enable'}</Button>}
                </Td>
              </tr>))}</tbody>
          </Table>
        )}
      </Card>
      {creating && <StaffDrawer onClose={() => setCreating(false)} onDone={() => { setCreating(false); refresh() }} />}
      <ConfirmDialog open={!!resetting} onOpenChange={(o) => !o && setResetting(null)} title="Reset MFA?" description={`${resetting?.email ?? ''} will be signed out everywhere and must enrol an authenticator again at next sign-in.`} confirmLabel="Reset MFA" danger loading={reset.isPending} onConfirm={() => resetting && reset.mutate(resetting.id)} />
    </>
  )
}

function StaffDrawer({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [v, setV] = useState({ email: '', password: '', first_name: '', last_name: '', role: 'support_agent' })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const m = useMutation({
    mutationFn: () => api(platformPath('staff/'), { method: 'POST', body: v }),
    onSuccess: () => { toast.success('Staff member added'); onDone() },
    onError: (e) => setErrors(e instanceof ApiError ? e.fieldErrors : {}),
  })
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setV({ ...v, [k]: e.target.value })
  return (
    <Drawer open onOpenChange={(o) => !o && onClose()} title="Add staff" description="They enrol an authenticator on first sign-in." footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="staff-form" loading={m.isPending}>Add</Button></>}>
      <form id="staff-form" className="space-y-4" onSubmit={(e) => { e.preventDefault(); setErrors({}); m.mutate() }}>
        <div className="grid grid-cols-2 gap-3">
          <FormField label="First name" htmlFor="sf-first" error={errors.first_name}><TextInput id="sf-first" value={v.first_name} onChange={set('first_name')} /></FormField>
          <FormField label="Last name" htmlFor="sf-last" error={errors.last_name}><TextInput id="sf-last" value={v.last_name} onChange={set('last_name')} /></FormField>
        </div>
        <FormField label="Email" htmlFor="sf-email" error={errors.email}><TextInput id="sf-email" type="email" value={v.email} onChange={set('email')} required /></FormField>
        <FormField label="Password" htmlFor="sf-pw" error={errors.password}><TextInput id="sf-pw" type="password" autoComplete="new-password" value={v.password} onChange={set('password')} required /></FormField>
        <FormField label="Role" htmlFor="sf-role" error={errors.role}><SelectInput id="sf-role" value={v.role} onChange={set('role')}>{Object.entries(ROLE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</SelectInput></FormField>
        {m.error && !Object.keys(errors).length && <Notice>{m.error.message}</Notice>}
      </form>
    </Drawer>
  )
}
