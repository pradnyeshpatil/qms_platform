import { useMutation, useQuery } from '@tanstack/react-query'
import { useLocation } from 'react-router-dom'
import { Button } from '@/components/kit/button'
import { Notice } from '@/components/kit/feedback'
import { api } from '@/lib/api'

type Provider = 'google'
type Intent = 'login' | 'register' | 'invite'

/** What each `?social_error=` code from the callback means for the person looking at the page. */
export const SOCIAL_ERRORS: Record<string, string> = {
  no_account: 'No account uses that email. Register your company first, or ask your admin for an invitation.',
  account_exists: 'You already have an account with that email. Sign in instead.',
  email_not_verified: 'Your Google account has not verified its email address, so we can’t use it.',
  invitation_invalid: 'Use the Google account that matches the email this invitation was sent to.',
  slug_taken: 'That workspace name was just taken. Choose another and try again.',
  account_disabled: 'This account is disabled. Contact your administrator.',
  account_conflict: 'That Google account is already linked to a different user.',
  not_allowed: 'Platform staff sign in on the staff page.',
  cancelled: 'Sign-in was cancelled.',
  invalid_state: 'That sign-in link expired. Please try again.',
  provider_error: 'Google could not complete the sign-in. Please try again.',
  invalid_token: 'We could not verify your sign-in. Please try again.',
  provider_disabled: 'That sign-in method is not available.',
}

export function useSocialProviders() {
  return useQuery({ queryKey: ['social-providers'], queryFn: () => api<Record<Provider, boolean>>('/api/v1/auth/social/providers/'), staleTime: 5 * 60_000, retry: false })
}

/** Shows the message for `?social_error=` (set by the backend when a provider sign-in fails). */
export function SocialErrorNotice() {
  const code = new URLSearchParams(useLocation().search).get('social_error')
  if (!code) return null
  return <Notice>{SOCIAL_ERRORS[code] ?? 'Sign-in with Google failed. Please try again.'}</Notice>
}

const GoogleMark = () => (
  <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden>
    <path fill="#4285F4" d="M22.5 12.27c0-.79-.07-1.54-.2-2.27H12v4.51h5.9a5.05 5.05 0 0 1-2.19 3.31v2.75h3.55c2.08-1.91 3.24-4.74 3.24-8.3z" />
    <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.55-2.75c-.98.66-2.24 1.05-3.73 1.05-2.87 0-5.3-1.94-6.17-4.55H2.16v2.84A11 11 0 0 0 12 23z" />
    <path fill="#FBBC05" d="M5.83 14.09a6.6 6.6 0 0 1 0-4.18V7.07H2.16a11 11 0 0 0 0 9.86l3.67-2.84z" />
    <path fill="#EA4335" d="M12 5.36c1.62 0 3.07.56 4.21 1.65l3.15-3.15C17.45 2.09 14.97 1 12 1A11 11 0 0 0 2.16 7.07l3.67 2.84C6.7 7.3 9.13 5.36 12 5.36z" />
  </svg>
)

/**
 * "Continue with Google". Renders nothing when it is not configured on the server.
 * `params` carries what the callback needs (invitation token, or company name and workspace for a sign-up);
 * `beforeStart` lets a form check its own fields first and return false to stop.
 */
export function SocialButtons({ intent, params = {}, beforeStart, dividerLabel = 'or' }: {
  intent: Intent; params?: Record<string, string>; beforeStart?: () => Promise<boolean> | boolean; dividerLabel?: string
}) {
  const providers = useSocialProviders()
  const start = useMutation({
    mutationFn: async (p: Provider) => {
      if (beforeStart && !(await beforeStart())) return
      const q = new URLSearchParams({ intent, ...params })
      const { url } = await api<{ url: string }>(`/api/v1/auth/social/${p}/start/?${q}`)
      window.location.assign(url)
    },
  })
  const on = providers.data
  if (!on || !on.google) return null
  const verb = intent === 'register' ? 'Sign up' : 'Continue'
  const busy = (p: Provider) => start.isPending && start.variables === p
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3 text-xs uppercase tracking-wider text-slate-400" role="separator"><span className="h-px flex-1 bg-slate-200" />{dividerLabel}<span className="h-px flex-1 bg-slate-200" /></div>
      {on.google && <Button variant="secondary" size="lg" className="w-full" loading={busy('google')} disabled={start.isPending} onClick={() => start.mutate('google')}><GoogleMark />{verb} with Google</Button>}
      {start.error && <Notice>{start.error.message}</Notice>}
    </div>
  )
}
