import { AlertTriangle } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useCan } from '@/features/auth/auth'
import { useSlug } from '@/layout/AppLayout'
import { useMySubscription } from './AccessAndPlanPages'

/** Shown to company admins (the only people who may read the subscription) when the workspace is read-only or in its grace period. */
export function SubscriptionBanner() {
  const slug = useSlug()
  const can = useCan()
  const admin = can('settings.manage')
  const q = useMySubscription(slug, admin)
  const s = q.data
  if (!admin || !s || (!s.read_only_mode && !s.in_grace_period)) return null
  return (
    <div role="status" className="mb-5 flex flex-wrap items-center gap-3 rounded-2xl bg-amber-50 px-4 py-3 text-sm text-amber-900 ring-1 ring-inset ring-amber-200">
      <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden />
      <p className="min-w-0 flex-1">{s.read_only_mode ? <><strong className="font-semibold">Workspace is read-only.</strong> Your subscription has ended, so changes are blocked. You can still view and export your data.</> : <><strong className="font-semibold">Your subscription has ended.</strong> You have a short grace period before the workspace becomes read-only.</>}</p>
      <Link to={`/${slug}/support`} className="font-medium underline">Contact support</Link>
      <Link to={`/${slug}/subscription`} className="font-medium underline">View plan</Link>
    </div>
  )
}
