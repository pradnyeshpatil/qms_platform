import { useMutation, useQueryClient } from '@tanstack/react-query'
import { MailWarning, X } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/kit/button'
import { ME_KEY, useCan, useMe } from '@/features/auth/auth'
import { api } from '@/lib/api'

const KEY = 'qms.verify-banner.dismissed'
const read = () => { try { return sessionStorage.getItem(KEY) === '1' } catch { return false } }

/** Slim reminder for people who may share reports but have not confirmed their email yet. Hidden for everyone else. */
export function EmailVerifyBanner() {
  const { data: me } = useMe()
  const can = useCan()
  const qc = useQueryClient()
  const [hidden, setHidden] = useState(read)
  const send = useMutation({
    mutationFn: () => api<{ sent: boolean }>('/api/v1/auth/send-verification/', { method: 'POST' }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ME_KEY }); toast.success(r.sent ? `Verification email sent to ${me?.email}` : 'Your email is already verified') },
    onError: (e: Error) => toast.error(e.message),
  })
  if (!me?.email || me.email_verified || hidden || !can('reports.share')) return null
  const dismiss = () => { setHidden(true); try { sessionStorage.setItem(KEY, '1') } catch { /* private mode: it simply comes back next visit */ } }
  return (
    <div role="status" className="mb-5 flex flex-wrap items-center gap-3 rounded-2xl bg-amber-50 px-4 py-3 text-sm text-amber-900 ring-1 ring-inset ring-amber-200">
      <MailWarning className="h-4 w-4 shrink-0" aria-hidden />
      <p className="min-w-0 flex-1">Confirm <strong className="font-semibold">{me.email}</strong> to share reports with customers.</p>
      <Button size="sm" variant="secondary" loading={send.isPending} onClick={() => send.mutate()}>Send verification email</Button>
      <button type="button" aria-label="Dismiss" onClick={dismiss} className="rounded-lg p-1 text-amber-700 hover:bg-amber-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500/60"><X className="h-4 w-4" /></button>
    </div>
  )
}
