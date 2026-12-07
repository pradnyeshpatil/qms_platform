import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PlatformLoginPage } from './PlatformLogin'
import { RequireStaff, RequireStaffPermission } from './PlatformLayout'
import { ReplyBox } from '@/features/support/Thread'
import { SubscriptionBanner } from '@/features/support/ReadOnlyBanner'
import type { Staff } from './api'

const respond = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
type Handler = (url: string, init?: RequestInit) => Promise<Response> | undefined
function stub(...handlers: Handler[]) {
  const fn = vi.fn((url: string, init?: RequestInit) => {
    for (const h of handlers) { const r = h(String(url), init); if (r) return r }
    return respond({ code: 'not_found', message: `No stub for ${url}` }, 404)
  })
  vi.stubGlobal('fetch', fn)
  return fn
}
const on = (part: string, body: unknown, status = 200): Handler => (url) => (url.includes(part) ? respond(body, status) : undefined)
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } })
afterEach(() => { vi.unstubAllGlobals(); document.cookie = 'csrftoken=; Max-Age=0' })

const staff = (role: Staff['role'], permissions: string[]): Staff => ({ id: 's1', email: 'a@x.io', first_name: 'A', last_name: 'B', role, is_active: true, mfa_enrolled: true, allowed_ips: [], permissions, created_at: '2026-01-01T00:00:00Z' })

describe('platform sign-in', () => {
  it('goes password -> authenticator code and lands on the platform', async () => {
    document.cookie = 'csrftoken=t'
    const fetchFn = stub(
      (url) => (url.endsWith('auth/me/') ? respond({ code: 'not_authenticated', message: 'no' }, 403) : undefined),
      on('auth/login/', { next: 'mfa_verify' }),
      on('auth/mfa/verify/', staff('superadmin', ['analytics.view'])),
    )
    render(<QueryClientProvider client={client()}><MemoryRouter initialEntries={['/platform/login']}><Routes>
      <Route path="/platform/login" element={<PlatformLoginPage />} /><Route path="/platform" element={<p>platform home</p>} />
    </Routes></MemoryRouter></QueryClientProvider>)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Email'), 'a@x.io')
    await user.type(screen.getByLabelText('Password'), 'pw')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    await user.type(await screen.findByLabelText('6-digit code'), '123456')
    await user.click(screen.getByRole('button', { name: 'Verify' }))
    expect(await screen.findByText('platform home')).toBeInTheDocument()
    const verifyCall = fetchFn.mock.calls.find(([u]) => String(u).includes('mfa/verify'))!
    expect(JSON.parse(String(verifyCall[1]?.body))).toEqual({ code: '123456' })
  })

  it('goes straight in when the server has the authenticator step switched off', async () => {
    document.cookie = 'csrftoken=t'
    let signedIn = false
    stub(
      (url) => (url.endsWith('auth/me/') ? (signedIn ? respond(staff('superadmin', [])) : respond({ message: 'no' }, 403)) : undefined),
      (url) => { if (url.includes('auth/login/')) { signedIn = true; return respond({ next: 'done' }) } },
    )
    render(<QueryClientProvider client={client()}><MemoryRouter initialEntries={['/platform/login']}><Routes>
      <Route path="/platform/login" element={<PlatformLoginPage />} /><Route path="/platform" element={<p>platform home</p>} />
    </Routes></MemoryRouter></QueryClientProvider>)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Email'), 'a@x.io')
    await user.type(screen.getByLabelText('Password'), 'pw')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByText('platform home')).toBeInTheDocument()
    expect(screen.queryByLabelText('6-digit code')).not.toBeInTheDocument()
  })

  it('enrols an authenticator first when the account has none', async () => {
    document.cookie = 'csrftoken=t'
    stub(
      (url) => (url.endsWith('auth/me/') ? respond({ code: 'x', message: 'no' }, 403) : undefined),
      on('auth/login/', { next: 'mfa_setup' }),
      on('mfa/setup/confirm/', staff('superadmin', [])),
      on('mfa/setup/', { secret: 'ABCDEF234567', otpauth_uri: 'otpauth://totp/x' }),
    )
    render(<QueryClientProvider client={client()}><MemoryRouter initialEntries={['/platform/login']}><Routes><Route path="/platform/login" element={<PlatformLoginPage />} /></Routes></MemoryRouter></QueryClientProvider>)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Email'), 'a@x.io')
    await user.type(screen.getByLabelText('Password'), 'pw')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByText('ABCDEF234567')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Confirm and sign in' })).toBeInTheDocument()
  })

  it('shows the server message on a bad password', async () => {
    document.cookie = 'csrftoken=t'
    stub((url) => (url.endsWith('auth/me/') ? respond({ message: 'no' }, 403) : undefined), on('auth/login/', { code: 'invalid_credentials', message: 'Invalid email or password.' }, 400))
    render(<QueryClientProvider client={client()}><MemoryRouter><PlatformLoginPage /></MemoryRouter></QueryClientProvider>)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Email'), 'a@x.io')
    await user.type(screen.getByLabelText('Password'), 'bad')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password.')
  })
})

describe('platform guards', () => {
  it('sends signed-out visitors to the staff login', async () => {
    stub(on('auth/me/', { message: 'no' }, 403))
    render(<QueryClientProvider client={client()}><MemoryRouter initialEntries={['/platform/companies']}><Routes>
      <Route path="/platform/login" element={<p>staff login</p>} />
      <Route path="/platform" element={<RequireStaff />}><Route path="companies" element={<p>secret</p>} /></Route>
    </Routes></MemoryRouter></QueryClientProvider>)
    expect(await screen.findByText('staff login')).toBeInTheDocument()
    expect(screen.queryByText('secret')).not.toBeInTheDocument()
  })

  it('hides a page when the role lacks the permission', async () => {
    stub(on('auth/me/', staff('support_agent', ['support.view'])))
    render(<QueryClientProvider client={client()}><MemoryRouter><RequireStaffPermission permission="staff.manage"><p>staff list</p></RequireStaffPermission></MemoryRouter></QueryClientProvider>)
    await waitFor(() => expect(screen.getByText('Your role can’t open this page')).toBeInTheDocument())
    expect(screen.queryByText('staff list')).not.toBeInTheDocument()
  })
})

describe('ReplyBox', () => {
  it('offers internal notes only to staff and sends the chosen visibility', async () => {
    const onSend = vi.fn()
    render(<ReplyBox allowInternal sending={false} onSend={onSend} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('radio', { name: 'Internal note' }))
    await user.type(screen.getByLabelText('Message'), 'check the logs')
    await user.click(screen.getByRole('button', { name: 'Send reply' }))
    expect(onSend).toHaveBeenCalledWith({ body: 'check the logs', files: [], visibility: 'internal' }, expect.any(Function))
  })

  it('has no internal option for customers and ignores empty messages', async () => {
    const onSend = vi.fn()
    render(<ReplyBox sending={false} onSend={onSend} />)
    expect(screen.queryByRole('radio', { name: 'Internal note' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send reply' })).toBeDisabled()
  })
})

describe('SubscriptionBanner', () => {
  const sub = (over: object) => ({ read_only_mode: false, in_grace_period: false, ...over })
  const mount = (perms: Record<string, string>) => {
    const me = { id: 'u', email: 'a@x.io', first_name: 'A', last_name: 'B', must_change_password: false, email_verified: true, memberships: [{ id: 'm', status: 'active', role: { id: 'r', name: 'Admin', system_key: null }, permissions: perms, company: { id: 'c', name: 'Acme', slug: 'acme' } }] }
    stub(on('auth/me/', me), on('/subscription/', sub({ read_only_mode: true })))
    render(<QueryClientProvider client={client()}><MemoryRouter initialEntries={['/acme/dashboard']}><Routes><Route path="/:slug/dashboard" element={<SubscriptionBanner />} /></Routes></MemoryRouter></QueryClientProvider>)
  }
  it('warns an admin when the workspace is read-only', async () => {
    mount({ 'settings.manage': 'all' })
    expect(await screen.findByText(/Workspace is read-only/)).toBeInTheDocument()
  })
  it('stays out of the way for people who cannot read the subscription', async () => {
    mount({ 'complaints.view': 'all' })
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.queryByText(/read-only/)).not.toBeInTheDocument()
  })
})
