import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { Card, CardHeading } from '@/components/kit/card'
import { Notice } from '@/components/kit/feedback'
import { FormField, SelectInput, Switch, TextInput } from '@/components/kit/inputs'
import { Modal } from '@/components/kit/overlay'
import { api } from '@/lib/api'
import { dateTime, shortDate } from '@/lib/format'
import type { Page } from '@/lib/types'
import { FEATURE_LABEL, LIMIT_LABEL, platformPath, SUBSCRIPTION_STATUSES, useStaffCan } from './api'
import type { Plan, PlatformSubscription, SubscriptionEvent } from './api'
import { Field, StatusChip } from './ui'

const toLocal = (iso: string | null) => (iso ? iso.slice(0, 10) : '')
const fromDay = (d: string) => (d ? new Date(`${d}T23:59:59`).toISOString() : null)

type Dialog = 'plan' | 'status' | 'trial' | 'terms' | null

export function SubscriptionManager({ sub, onChanged }: { sub: PlatformSubscription; onChanged: () => void }) {
  const can = useStaffCan()
  const [dialog, setDialog] = useState<Dialog>(null)
  const manage = can('subscriptions.manage')
  const events = useQuery({ queryKey: ['platform', 'sub-events', sub.id, sub.updated_at], queryFn: () => api<SubscriptionEvent[]>(platformPath(`subscriptions/${sub.id}/events/`)) })
  const close = () => setDialog(null)
  const done = () => { close(); onChanged() }
  return (
    <Card>
      <CardHeading title="Subscription" hint="Managed by hand. A payment gateway can update the same record later." action={manage && (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" onClick={() => setDialog('plan')}>Change plan</Button>
          <Button size="sm" variant="secondary" onClick={() => setDialog('status')}>Set status</Button>
          {sub.status === 'trialing' && <Button size="sm" variant="secondary" onClick={() => setDialog('trial')}>Extend trial</Button>}
          <Button size="sm" variant="secondary" onClick={() => setDialog('terms')}>Terms and limits</Button>
        </div>)} />
      <div className="space-y-5 p-5">
        {sub.read_only_mode && <Notice tone="warning" title="Workspace is read-only">The subscription ended and the grace period is over. Nothing is deleted.</Notice>}
        {sub.in_grace_period && <Notice tone="info" title="In grace period">Access has ended but the workspace is still fully usable for now.</Notice>}
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Field label="Plan">{sub.plan.name}</Field>
          <Field label="Status"><StatusChip value={sub.effective_status} /></Field>
          <Field label="Trial ends">{shortDate(sub.trial_ends_at)}</Field>
          <Field label="Period ends">{shortDate(sub.current_period_end)}</Field>
          <Field label="Grace days">{sub.grace_days ?? 'Default'}</Field>
          <Field label="Billing provider">{sub.billing_provider || 'Manual'}</Field>
          <Field label="Notes">{sub.notes || '—'}</Field>
        </dl>
        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Effective limits</p>
            <dl className="space-y-1 text-sm">{Object.entries(sub.limits).map(([k, v]) => <div key={k} className="flex justify-between"><dt className="text-slate-500">{LIMIT_LABEL[k] ?? k}{sub.overrides.limits && k in sub.overrides.limits && <span className="ml-1 text-xs text-indigo-600">(override)</span>}</dt><dd className="tabular-nums text-slate-800">{v}</dd></div>)}{Object.keys(sub.limits).length === 0 && <p className="text-slate-500">Unlimited</p>}</dl>
          </div>
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Features</p>
            <dl className="space-y-1 text-sm">{Object.entries(sub.features).map(([k, v]) => <div key={k} className="flex justify-between"><dt className="text-slate-500">{FEATURE_LABEL[k] ?? k}</dt><dd className={v ? 'text-emerald-700' : 'text-slate-400'}>{v ? 'Included' : 'Not included'}</dd></div>)}</dl>
          </div>
        </div>
        <div>
          <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">History</p>
          {events.isLoading ? <p className="text-sm text-slate-500">Loading…</p> : (events.data ?? []).length === 0 ? <p className="text-sm text-slate-500">No events yet.</p> : (
            <ul className="divide-y divide-slate-100 text-sm">{events.data!.slice(0, 12).map((e) => <li key={e.id} className="flex flex-wrap justify-between gap-2 py-2"><span><span className="font-medium text-slate-800">{e.type.replace(/[._]/g, ' ')}</span>{e.note && <span className="text-slate-500"> · {e.note}</span>}<span className="text-slate-400"> · {e.actor_name || 'System'}</span></span><span className="text-xs text-slate-400">{dateTime(e.created_at)}</span></li>)}</ul>
          )}
        </div>
      </div>
      {dialog === 'plan' && <PlanDialog sub={sub} onClose={close} onDone={done} />}
      {dialog === 'status' && <StatusDialog sub={sub} onClose={close} onDone={done} />}
      {dialog === 'trial' && <TrialDialog sub={sub} onClose={close} onDone={done} />}
      {dialog === 'terms' && <TermsDialog sub={sub} onClose={close} onDone={done} />}
    </Card>
  )
}

function useAction<T>(sub: PlatformSubscription, path: string, method: string, onDone: () => void, msg: string) {
  return useMutation({
    mutationFn: (body: T) => api(platformPath(`subscriptions/${sub.id}/${path}/`), { method, body }),
    onSuccess: () => { toast.success(msg); onDone() },
  })
}

type DialogProps = { sub: PlatformSubscription; onClose: () => void; onDone: () => void }

function Footer({ onClose, loading, label = 'Save' }: { onClose: () => void; loading: boolean; label?: string }) {
  return <><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="sub-form" loading={loading}>{label}</Button></>
}

function PlanDialog({ sub, onClose, onDone }: DialogProps) {
  const plans = useQuery({ queryKey: ['platform', 'plans'], queryFn: () => api<Page<Plan>>(platformPath('plans/')) })
  const [code, setCode] = useState(sub.plan.code)
  const [note, setNote] = useState('')
  const m = useAction<{ plan: string; note: string }>(sub, 'change-plan', 'POST', onDone, 'Plan changed')
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title="Change plan" footer={<Footer onClose={onClose} loading={m.isPending} />}>
      <form id="sub-form" className="space-y-4" onSubmit={(e) => { e.preventDefault(); m.mutate({ plan: code, note }) }}>
        <FormField label="Plan" htmlFor="sp-plan"><SelectInput id="sp-plan" value={code} onChange={(e) => setCode(e.target.value)}>{(plans.data?.results ?? [sub.plan]).map((p) => <option key={p.code} value={p.code}>{p.name}{p.is_active ? '' : ' (inactive)'}</option>)}</SelectInput></FormField>
        <FormField label="Note" htmlFor="sp-note" optional><TextInput id="sp-note" value={note} onChange={(e) => setNote(e.target.value)} /></FormField>
        {m.error && <Notice>{m.error.message}</Notice>}
      </form>
    </Modal>
  )
}

function StatusDialog({ sub, onClose, onDone }: DialogProps) {
  const [status, setStatus] = useState(sub.status)
  const [end, setEnd] = useState(toLocal(sub.current_period_end))
  const [note, setNote] = useState('')
  const m = useAction<Record<string, unknown>>(sub, 'set-status', 'POST', onDone, 'Status updated')
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title="Set status" description="Use this when a customer pays or stops paying." footer={<Footer onClose={onClose} loading={m.isPending} />}>
      <form id="sub-form" className="space-y-4" onSubmit={(e) => { e.preventDefault(); m.mutate({ status, note, ...(end ? { current_period_end: fromDay(end) } : {}) }) }}>
        <FormField label="Status" htmlFor="ss-status"><SelectInput id="ss-status" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>{SUBSCRIPTION_STATUSES.map((s) => <option key={s} value={s}>{s.replace('_', ' ')}</option>)}</SelectInput></FormField>
        <FormField label="Paid until" htmlFor="ss-end" optional hint="Leave blank to keep the current period end."><TextInput id="ss-end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></FormField>
        <FormField label="Note" htmlFor="ss-note" optional><TextInput id="ss-note" value={note} onChange={(e) => setNote(e.target.value)} /></FormField>
        {m.error && <Notice>{m.error.message}</Notice>}
      </form>
    </Modal>
  )
}

function TrialDialog({ sub, onClose, onDone }: DialogProps) {
  const [days, setDays] = useState('14')
  const [note, setNote] = useState('')
  const m = useAction<{ days: number; note: string }>(sub, 'extend-trial', 'POST', onDone, 'Trial extended')
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title="Extend trial" description={`Currently ends ${shortDate(sub.trial_ends_at)}.`} footer={<Footer onClose={onClose} loading={m.isPending} label="Extend" />}>
      <form id="sub-form" className="space-y-4" onSubmit={(e) => { e.preventDefault(); m.mutate({ days: Number(days), note }) }}>
        <FormField label="Extra days" htmlFor="st-days"><TextInput id="st-days" type="number" min={1} value={days} onChange={(e) => setDays(e.target.value)} /></FormField>
        <FormField label="Note" htmlFor="st-note" optional><TextInput id="st-note" value={note} onChange={(e) => setNote(e.target.value)} /></FormField>
        {m.error && <Notice>{m.error.message}</Notice>}
      </form>
    </Modal>
  )
}

/** Per-company limits on top of the plan: blank means "use the plan's value". */
function TermsDialog({ sub, onClose, onDone }: DialogProps) {
  const [end, setEnd] = useState(toLocal(sub.current_period_end))
  const [grace, setGrace] = useState(sub.grace_days === null ? '' : String(sub.grace_days))
  const [notes, setNotes] = useState(sub.notes)
  const [provider, setProvider] = useState(sub.billing_provider)
  const [customer, setCustomer] = useState(sub.external_customer_id)
  const limitKeys = Object.keys(LIMIT_LABEL)
  const [limits, setLimits] = useState<Record<string, string>>(() => Object.fromEntries(limitKeys.map((k) => [k, sub.overrides.limits?.[k] === undefined ? '' : String(sub.overrides.limits[k])])))
  const [features, setFeatures] = useState<Record<string, boolean | undefined>>({ ...(sub.overrides.features ?? {}) })
  const m = useAction<Record<string, unknown>>(sub, 'terms', 'PATCH', onDone, 'Terms saved')
  const submit = () => {
    const l = Object.fromEntries(Object.entries(limits).filter(([, v]) => v !== '').map(([k, v]) => [k, Number(v)]))
    const f = Object.fromEntries(Object.entries(features).filter(([, v]) => v !== undefined))
    m.mutate({ current_period_end: fromDay(end), grace_days: grace === '' ? null : Number(grace), notes, billing_provider: provider, external_customer_id: customer, overrides: { limits: l, features: f } })
  }
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title="Terms and limits" description="Overrides apply to this company only and win over the plan." footer={<Footer onClose={onClose} loading={m.isPending} />}>
      <form id="sub-form" className="space-y-4" onSubmit={(e) => { e.preventDefault(); submit() }}>
        <div className="grid grid-cols-2 gap-3">
          <FormField label="Period ends" htmlFor="sm-end"><TextInput id="sm-end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></FormField>
          <FormField label="Grace days" htmlFor="sm-grace" hint="Blank uses the default."><TextInput id="sm-grace" type="number" min={0} max={365} value={grace} onChange={(e) => setGrace(e.target.value)} /></FormField>
        </div>
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Limit overrides</p>
        <div className="grid grid-cols-2 gap-3">
          {limitKeys.map((k) => <FormField key={k} label={LIMIT_LABEL[k]} htmlFor={`sm-${k}`} hint={`Plan: ${sub.plan.limits[k] ?? 'unlimited'}`}><TextInput id={`sm-${k}`} type="number" min={0} placeholder="Use plan" value={limits[k]} onChange={(e) => setLimits({ ...limits, [k]: e.target.value })} /></FormField>)}
        </div>
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Feature overrides</p>
        {Object.keys(FEATURE_LABEL).map((k) => (
          <div key={k} className="flex items-center justify-between gap-3 text-sm">
            <span className="text-slate-700">{FEATURE_LABEL[k]} <span className="text-xs text-slate-400">(plan: {sub.plan.features[k] ? 'included' : 'not included'})</span></span>
            <div className="flex items-center gap-2">
              {features[k] !== undefined && <button type="button" className="text-xs text-indigo-600 hover:text-indigo-800" onClick={() => setFeatures({ ...features, [k]: undefined })}>Use plan</button>}
              <Switch label={FEATURE_LABEL[k]} checked={features[k] ?? !!sub.plan.features[k]} onChange={(v) => setFeatures({ ...features, [k]: v })} />
            </div>
          </div>
        ))}
        <FormField label="Notes" htmlFor="sm-notes" optional><TextInput id="sm-notes" value={notes} onChange={(e) => setNotes(e.target.value)} /></FormField>
        <div className="grid grid-cols-2 gap-3">
          <FormField label="Billing provider" htmlFor="sm-prov" optional><TextInput id="sm-prov" value={provider} onChange={(e) => setProvider(e.target.value)} /></FormField>
          <FormField label="External customer ID" htmlFor="sm-cust" optional><TextInput id="sm-cust" value={customer} onChange={(e) => setCustomer(e.target.value)} /></FormField>
        </div>
        {m.error && <Notice>{m.error.message}</Notice>}
      </form>
    </Modal>
  )
}
