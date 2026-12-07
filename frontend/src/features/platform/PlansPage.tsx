import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Tags } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { Card, PageTitle } from '@/components/kit/card'
import { EmptyPanel, ErrorPanel, ListSkeleton, Notice } from '@/components/kit/feedback'
import { FormField, SelectInput, Switch, TextInput } from '@/components/kit/inputs'
import { Chip } from '@/components/kit/pills'
import { Drawer } from '@/components/kit/overlay'
import { Table, Td, Th } from '@/components/kit/table'
import { api, ApiError } from '@/lib/api'
import type { Page } from '@/lib/types'
import { FEATURE_LABEL, LIMIT_LABEL, platformPath, useStaffCan } from './api'
import type { Plan } from './api'
import { RequireStaffPermission } from './PlatformLayout'
import { money } from './ui'

export function PlansPage() {
  return <RequireStaffPermission permission="subscriptions.view"><Plans /></RequireStaffPermission>
}

function Plans() {
  const can = useStaffCan()
  const [editing, setEditing] = useState<Plan | 'new' | null>(null)
  const q = useQuery({ queryKey: ['platform', 'plans'], queryFn: () => api<Page<Plan>>(platformPath('plans/')) })
  const summary = (p: Plan) => Object.keys(LIMIT_LABEL).map((k) => `${LIMIT_LABEL[k]}: ${p.limits[k] ?? '∞'}`).join(' · ')
  return (
    <>
      <PageTitle title="Plans" subtitle="Price, limits and features are data. Change them here, no deploy needed. A missing limit means unlimited." actions={can('plans.manage') && <Button onClick={() => setEditing('new')}><Plus className="h-4 w-4" />New plan</Button>} />
      <Card className="overflow-hidden">
        {q.isLoading ? <ListSkeleton rows={3} /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.data!.results.length === 0 ? <EmptyPanel icon={<Tags className="h-6 w-6" />} title="No plans yet" /> : (
          <Table>
            <thead><tr><Th>Plan</Th><Th>Price</Th><Th>Limits</Th><Th>Status</Th><Th><span className="sr-only">Actions</span></Th></tr></thead>
            <tbody>{q.data!.results.map((p) => (
              <tr key={p.id}>
                <Td><span className="font-medium text-slate-900">{p.name}</span><span className="block text-xs text-slate-400">{p.code}</span></Td>
                <Td className="whitespace-nowrap">{money(p.price, p.currency)} / {p.interval}</Td>
                <Td className="max-w-md text-xs">{summary(p)}</Td>
                <Td>{p.is_active ? <Chip tone="emerald">Active</Chip> : <Chip>Inactive</Chip>}</Td>
                <Td className="text-right">{can('plans.manage') && <Button size="sm" variant="secondary" onClick={() => setEditing(p)}>Edit</Button>}</Td>
              </tr>))}</tbody>
          </Table>
        )}
      </Card>
      {editing && <PlanDrawer plan={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
    </>
  )
}

function PlanDrawer({ plan, onClose }: { plan: Plan | null; onClose: () => void }) {
  const qc = useQueryClient()
  const keys = Object.keys(LIMIT_LABEL)
  const [v, setV] = useState({ code: plan?.code ?? '', name: plan?.name ?? '', description: plan?.description ?? '', price: plan?.price ?? '0', currency: plan?.currency ?? 'USD', interval: plan?.interval ?? 'month', sort_order: String(plan?.sort_order ?? 0), is_active: plan?.is_active ?? true })
  const [limits, setLimits] = useState<Record<string, string>>(() => Object.fromEntries(keys.map((k) => [k, plan?.limits[k] === undefined ? '' : String(plan.limits[k])])))
  const [features, setFeatures] = useState<Record<string, boolean>>(() => Object.fromEntries(Object.keys(FEATURE_LABEL).map((k) => [k, plan?.features[k] ?? true])))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const m = useMutation({
    mutationFn: () => {
      const body = {
        ...v, sort_order: Number(v.sort_order),
        limits: Object.fromEntries(Object.entries(limits).filter(([, x]) => x !== '').map(([k, x]) => [k, Number(x)])),
        features,
      }
      return plan ? api(platformPath(`plans/${plan.id}/`), { method: 'PATCH', body }) : api(platformPath('plans/'), { method: 'POST', body })
    },
    onSuccess: () => { toast.success(plan ? 'Plan saved' : 'Plan created'); qc.invalidateQueries({ queryKey: ['platform'] }); onClose() },
    onError: (e) => setErrors(e instanceof ApiError ? e.fieldErrors : {}),
  })
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setV({ ...v, [k]: e.target.value })
  return (
    <Drawer open onOpenChange={(o) => !o && onClose()} title={plan ? `Edit ${plan.name}` : 'New plan'} description="Changes apply to every company on this plan straight away." footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="plan-form" loading={m.isPending}>Save</Button></>}>
      <form id="plan-form" className="space-y-4" onSubmit={(e) => { e.preventDefault(); setErrors({}); m.mutate() }}>
        <div className="grid grid-cols-2 gap-3">
          <FormField label="Code" htmlFor="pl-code" error={errors.code} hint="Short and permanent, e.g. standard."><TextInput id="pl-code" value={v.code} disabled={!!plan} onChange={set('code')} required /></FormField>
          <FormField label="Name" htmlFor="pl-name" error={errors.name}><TextInput id="pl-name" value={v.name} onChange={set('name')} required /></FormField>
        </div>
        <FormField label="Description" htmlFor="pl-desc" optional><TextInput id="pl-desc" value={v.description} onChange={set('description')} /></FormField>
        <div className="grid grid-cols-3 gap-3">
          <FormField label="Price" htmlFor="pl-price" error={errors.price} hint="0 while everything is free."><TextInput id="pl-price" type="number" min={0} step="0.01" value={v.price} onChange={set('price')} /></FormField>
          <FormField label="Currency" htmlFor="pl-cur" error={errors.currency}><TextInput id="pl-cur" maxLength={3} value={v.currency} onChange={(e) => setV({ ...v, currency: e.target.value.toUpperCase() })} /></FormField>
          <FormField label="Billed" htmlFor="pl-int"><SelectInput id="pl-int" value={v.interval} onChange={set('interval')}><option value="month">Monthly</option><option value="year">Yearly</option></SelectInput></FormField>
        </div>
        <p className="pt-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Limits (blank = unlimited)</p>
        <div className="grid grid-cols-2 gap-3">
          {keys.map((k) => <FormField key={k} label={LIMIT_LABEL[k]} htmlFor={`pl-${k}`}><TextInput id={`pl-${k}`} type="number" min={0} placeholder="Unlimited" value={limits[k]} onChange={(e) => setLimits({ ...limits, [k]: e.target.value })} /></FormField>)}
        </div>
        {errors.limits && <Notice>{errors.limits}</Notice>}
        <p className="pt-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Features</p>
        {Object.keys(FEATURE_LABEL).map((k) => <div key={k} className="flex items-center justify-between text-sm text-slate-700">{FEATURE_LABEL[k]}<Switch label={FEATURE_LABEL[k]} checked={features[k]} onChange={(x) => setFeatures({ ...features, [k]: x })} /></div>)}
        <div className="flex items-center justify-between pt-2 text-sm text-slate-700">Plan is available to assign<Switch label="Active" checked={v.is_active} onChange={(x) => setV({ ...v, is_active: x })} /></div>
        {m.error && !Object.keys(errors).length && <Notice>{m.error.message}</Notice>}
      </form>
    </Drawer>
  )
}
