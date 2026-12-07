import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { Button } from '@/components/kit/button'
import { Notice } from '@/components/kit/feedback'
import { FormField, TextInput } from '@/components/kit/inputs'
import { api } from '@/lib/api'
import { platformPath, STAFF_KEY, useStaff } from './api'
import type { Staff } from './api'

type Step = 'password' | 'mfa_setup' | 'mfa_verify'

/** Two-step staff sign-in: password, then an authenticator code (first time: enrol the app, then confirm a code). */
export function PlatformLoginPage() {
  const qc = useQueryClient()
  const nav = useNavigate()
  const { data: staff } = useStaff()
  const [step, setStep] = useState<Step>('password')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [enrol, setEnrol] = useState<{ secret: string; otpauth_uri: string } | null>(null)

  const done = (s: Staff) => { qc.setQueryData(STAFF_KEY, s); nav('/platform', { replace: true }) }
  const login = useMutation({
    mutationFn: () => api<{ next: Step | 'done' }>(platformPath('auth/login/'), { method: 'POST', body: { email, password } }),
    onSuccess: async (r) => {
      // Authenticator step switched off on the server: the password alone signed us in.
      if (r.next === 'done') return done(await api<Staff>(platformPath('auth/me/')))
      setCode('')
      if (r.next === 'mfa_setup') setEnrol(await api(platformPath('auth/mfa/setup/'), { method: 'POST' }))
      setStep(r.next)
    },
  })
  const verify = useMutation({
    mutationFn: () => api<Staff>(platformPath(step === 'mfa_setup' ? 'auth/mfa/setup/confirm/' : 'auth/mfa/verify/'), { method: 'POST', body: { code: code.trim() } }),
    onSuccess: done,
  })
  if (staff) return <Navigate to="/platform" replace />

  return (
    <div className="bg-app flex min-h-screen items-center justify-center px-5 py-12">
      <div className="w-full max-w-md rounded-3xl border border-slate-200/70 bg-white p-8 shadow-[var(--shadow-card)] sm:p-9">
        <div className="mb-8 flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-white"><ShieldCheck className="h-5 w-5" aria-hidden /></span>
          <span className="text-[15px] font-semibold text-slate-900">QMS Platform staff</span>
        </div>
        {step === 'password' ? (
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); login.mutate() }}>
            <h1 className="text-[28px] font-semibold tracking-tight text-slate-900">Staff sign-in</h1>
            <FormField label="Email" htmlFor="pemail"><TextInput id="pemail" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></FormField>
            <FormField label="Password" htmlFor="ppassword"><TextInput id="ppassword" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></FormField>
            {login.error && <Notice>{login.error.message}</Notice>}
            <Button type="submit" size="lg" className="w-full" loading={login.isPending}>Continue</Button>
          </form>
        ) : (
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); verify.mutate() }}>
            <h1 className="text-[28px] font-semibold tracking-tight text-slate-900">{step === 'mfa_setup' ? 'Set up your authenticator' : 'Enter your code'}</h1>
            {step === 'mfa_setup' && enrol ? (
              <div className="space-y-3 text-sm text-slate-600">
                <p>Add this account to an authenticator app (Google Authenticator, 1Password, Authy…). Scan it from the link below, or type the secret in by hand.</p>
                <p><a className="font-medium text-indigo-600 hover:text-indigo-800" href={enrol.otpauth_uri}>Open in authenticator app</a></p>
                <p className="rounded-xl bg-slate-50 px-3 py-2 font-mono text-[13px] tracking-wider text-slate-800 ring-1 ring-slate-200 break-all select-all" aria-label="Authenticator secret">{enrol.secret}</p>
                <p>Then enter the 6-digit code it shows to finish.</p>
              </div>
            ) : <p className="text-sm text-slate-500">Open your authenticator app and enter the 6-digit code.</p>}
            <FormField label="6-digit code" htmlFor="pcode"><TextInput id="pcode" inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={code} onChange={(e) => setCode(e.target.value)} required autoFocus /></FormField>
            {verify.error && <Notice>{verify.error.message}</Notice>}
            <Button type="submit" size="lg" className="w-full" loading={verify.isPending}>{step === 'mfa_setup' ? 'Confirm and sign in' : 'Verify'}</Button>
            <Button variant="ghost" className="w-full" onClick={() => { setStep('password'); setPassword(''); setEnrol(null); verify.reset() }}>Back</Button>
          </form>
        )}
      </div>
    </div>
  )
}
