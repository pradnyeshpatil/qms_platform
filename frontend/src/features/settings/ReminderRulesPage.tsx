import { BellRing } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/kit/button'
import { Card, PageTitle } from '@/components/kit/card'
import { ErrorPanel, ListSkeleton, Notice } from '@/components/kit/feedback'
import { Switch, TextInput } from '@/components/kit/inputs'
import { RequirePermission } from '@/features/auth/auth'
import { useReminderRules, useSaveRule, type ReminderRule } from '@/features/notifications/api'
import { ApiError } from '@/lib/api'

function RuleRow({ rule }: { rule: ReminderRule }) {
  const save = useSaveRule()
  const [days, setDays] = useState(String(rule.days))
  const n = Number(days)
  const valid = Number.isInteger(n) && n >= 1 && n <= 60
  const dirty = valid && n !== rule.days
  const err = save.error instanceof ApiError ? save.error.fieldErrors.days : undefined
  return (
    <li className="flex flex-wrap items-center justify-between gap-4 py-4">
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-slate-900">{rule.label}</p>
        <p className="text-xs text-slate-500">{rule.mode === 'due_soon' ? 'One reminder, N days before the date.' : 'Repeats every N days until it is done.'}</p>
        {(err || (!valid && days !== '')) && <p role="alert" className="mt-1 text-xs text-rose-600">{err ?? 'Use a whole number from 1 to 60.'}</p>}
      </div>
      <div className="flex items-center gap-3">
        <label className="flex items-center gap-2 text-sm text-slate-600">
          <span>Days</span>
          <TextInput aria-label={`Days for ${rule.label}`} type="number" min={1} max={60} value={days} onChange={(e) => setDays(e.target.value)} className="h-9 w-20" />
        </label>
        <Button size="sm" variant="secondary" disabled={!dirty} loading={save.isPending} onClick={() => save.mutate({ key: rule.key, days: n })}>Save</Button>
        <Switch label={`Enable ${rule.label}`} checked={rule.enabled} disabled={save.isPending} onChange={(v) => save.mutate({ key: rule.key, enabled: v })} />
      </div>
    </li>
  )
}

export function ReminderRulesPage() {
  const q = useReminderRules()
  return (
    <RequirePermission permission="notifications.configure">
      <PageTitle title="Reminder rules" subtitle="When people are reminded about deadlines. Applies to everyone in your company." />
      <div className="mb-5"><Notice tone="info" title="How reminders work">Reminders go to the task assignee, the complaint owner and assignees, and the 8D team leader. Each person gets a given reminder once, and nothing is sent before 7:00 in your company’s time zone.</Notice></div>
      <Card className="px-6">
        {q.isLoading ? <ListSkeleton rows={6} /> : q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : (
          <ul className="divide-y divide-slate-100">{q.data!.map((r) => <RuleRow key={`${r.key}-${r.days}`} rule={r} />)}</ul>
        )}
      </Card>
      <p className="mt-4 flex items-center gap-2 text-xs text-slate-400"><BellRing className="h-3.5 w-3.5" /> Changes take effect at the next hourly check.</p>
    </RequirePermission>
  )
}
