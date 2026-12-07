import { useSearchParams } from 'react-router-dom'
import { Chip } from '@/components/kit/pills'
import { TICKET_STATUS_LABEL } from './api'

type Tone = 'slate' | 'indigo' | 'rose' | 'amber' | 'emerald'
const TONES: Record<string, Tone> = {
  active: 'emerald', trialing: 'indigo', past_due: 'amber', cancelled: 'slate', expired: 'rose', suspended: 'rose',
  pending: 'amber', approved: 'emerald', denied: 'rose', revoked: 'slate', ended: 'slate',
  open: 'indigo', in_progress: 'indigo', waiting_customer: 'amber', waiting_support: 'amber', resolved: 'emerald', closed: 'slate',
  low: 'slate', normal: 'slate', high: 'amber', urgent: 'rose',
}
const words = (s: string) => s.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

export const StatusChip = ({ value }: { value: string | null | undefined }) =>
  value ? <Chip tone={TONES[value] ?? 'slate'}>{TICKET_STATUS_LABEL[value] ?? words(value)}</Chip> : <span className="text-slate-400">—</span>

/** Filters and the page number live in the URL so views can be shared and survive a refresh. */
export function useUrlFilters() {
  const [sp, setSp] = useSearchParams()
  const get = (k: string) => sp.get(k) ?? ''
  const set = (patch: Record<string, string>) => {
    const n = new URLSearchParams(sp)
    for (const [k, v] of Object.entries(patch)) { if (v) n.set(k, v); else n.delete(k) }
    if (!('page' in patch)) n.delete('page')
    setSp(n, { replace: true })
  }
  const page = Math.max(1, Number(get('page') || 1))
  return { get, set, page, clear: () => setSp(new URLSearchParams(), { replace: true }) }
}

export const money = (price: string | number, currency = 'USD') =>
  new Intl.NumberFormat(undefined, { style: 'currency', currency }).format(Number(price))

export const Field = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div><dt className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</dt><dd className="mt-0.5 text-sm text-slate-800">{children}</dd></div>
)
