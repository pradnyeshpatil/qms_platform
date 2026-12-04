import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { EightDDetail } from '@/features/eight-d/types'
import { ForgotPasswordPage } from '@/features/auth/AuthPages'
import { NotificationBell } from '@/features/notifications/NotificationBell'
import { notificationPath } from '@/features/notifications/api'
import { ReminderRulesPage } from '@/features/settings/ReminderRulesPage'
import { PublicSharePage } from './PublicSharePage'
import { ShareDialog } from './ShareLinks'

const respond = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
const err = (_status: number, code: string, message: string, fields: Record<string, string[]> = {}) => ({ code, message, detail: message, fields, request_id: '' })

type Handler = (url: string, init?: RequestInit) => Promise<Response> | undefined
/** Route fake: first handler returning a response wins; anything else is a 404 so missing stubs fail loudly. */
function stub(...handlers: Handler[]) {
  const fn = vi.fn((url: string, init?: RequestInit) => {
    for (const h of handlers) { const r = h(String(url), init); if (r) return r }
    return respond(err(404, 'not_found', `No stub for ${url}`), 404)
  })
  vi.stubGlobal('fetch', fn)
  return fn
}
const on = (part: string, body: unknown, status = 200): Handler => (url) => (url.includes(part) ? respond(body, status) : undefined)

function renderAt(path: string, pattern: string, ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes><Route path={pattern} element={ui} /></Routes></MemoryRouter></QueryClientProvider>)
}

afterEach(() => vi.unstubAllGlobals())

const meta = { company_name: 'Acme Metals', report_number: '8D-2026-00001', title: 'Cracked housing', revision: 1, requires_password: false, allow_download_pdf: true, expires_at: '2030-01-01T00:00:00Z' }
const payload = {
  company_name: 'Acme Metals', revision: 1, kind: 'approved', shared_at: '2026-01-01T00:00:00Z', expires_at: '2030-01-01T00:00:00Z', allow_download_pdf: true,
  comments: [{ author: 'Ann', body: 'We have contained the lot.', created_at: '2026-01-02T00:00:00Z' }],
  report: {
    report: { number: '8D-2026-00001', complaint_number: 'CMP-1', customer_name: 'Globex', status: 'approved' },
    sections: [{ code: 'D4', status: 'complete' }],
    d0: {}, d2: { problem_statement: 'Housing cracked in service' }, d4: { root_cause: 'Worn tool' }, d8: {},
    team_members: [{ name: 'Ann', role: 'Team leader' }], containment_actions: [], why_steps: [], fishbone_causes: [],
    corrective_actions: [], validations: [], preventive_actions: [], approvals: [], custom_data: {},
  },
}

describe('public share page', () => {
  it('shows the report, the customer-visible notes and a PDF button', async () => {
    stub(on('/report/', payload), on('/api/v1/public/share/tok', meta))
    renderAt('/s/tok', '/s/:token', <PublicSharePage />)
    expect(await screen.findByRole('heading', { name: 'Cracked housing' })).toBeInTheDocument()
    expect(screen.getByText('Worn tool')).toBeInTheDocument()
    expect(screen.getByText('Housing cracked in service')).toBeInTheDocument()
    expect(screen.getByText('We have contained the lot.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download pdf/i })).toBeInTheDocument()
    expect(document.head.querySelector('meta[name="robots"]')?.getAttribute('content')).toContain('noindex')
  })

  it('hides the PDF button when the link does not allow it', async () => {
    stub(on('/report/', { ...payload, allow_download_pdf: false }), on('/api/v1/public/share/tok', { ...meta, allow_download_pdf: false }))
    renderAt('/s/tok', '/s/:token', <PublicSharePage />)
    await screen.findByRole('heading', { name: 'Cracked housing' })
    expect(screen.queryByRole('button', { name: /download pdf/i })).not.toBeInTheDocument()
  })

  it('asks for the password first and only then loads the report, sending the access token as a header', async () => {
    const fetchMock = stub(
      (url, init) => (url.includes('/unlock/') ? (JSON.parse(String(init?.body)).password === 'right-pass-1' ? respond({ access: 'ACCESS' }) : respond(err(400, 'validation_error', 'Please correct the highlighted fields.', { password: ['That password is not right.'] }), 400)) : undefined),
      (url, init) => (url.includes('/report/') ? ((init?.headers as Record<string, string>)?.['X-Share-Access'] === 'ACCESS' ? respond(payload) : respond(err(401, 'password_required', 'Enter the password.'), 401)) : undefined),
      on('/api/v1/public/share/tok', { ...meta, requires_password: true }),
    )
    renderAt('/s/tok', '/s/:token', <PublicSharePage />)
    const user = userEvent.setup()
    await screen.findByText(/enter the password you were given/i)
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes('/report/'))).toBe(false) // nothing leaks before unlocking
    await user.type(screen.getByLabelText('Password'), 'wrong')
    await user.click(screen.getByRole('button', { name: 'Open report' }))
    expect(await screen.findByText('That password is not right.')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('Password'))
    await user.type(screen.getByLabelText('Password'), 'right-pass-1')
    await user.click(screen.getByRole('button', { name: 'Open report' }))
    expect(await screen.findByRole('heading', { name: 'Cracked housing' })).toBeInTheDocument()
  })

  it.each([
    [410, 'link_expired', 'This link has expired'],
    [410, 'link_revoked', 'This link is no longer available'],
    [404, 'not_found', 'We can’t find that link'],
  ])('explains an unavailable link (%s %s)', async (status, code, title) => {
    stub((url) => (url.includes('/api/v1/public/share/') ? respond(err(status, code, 'x'), status) : undefined))
    renderAt('/s/tok', '/s/:token', <PublicSharePage />)
    expect(await screen.findByText(title)).toBeInTheDocument()
  })

  it('says so when the link is locked after too many wrong passwords', async () => {
    stub(
      (url) => (url.includes('/unlock/') ? respond(err(429, 'link_locked', 'Too many wrong passwords.'), 429) : undefined),
      on('/api/v1/public/share/tok', { ...meta, requires_password: true }),
    )
    renderAt('/s/tok', '/s/:token', <PublicSharePage />)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Password'), 'whatever')
    await user.click(screen.getByRole('button', { name: 'Open report' }))
    expect(await screen.findByText('Too many wrong passwords')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open report' })).toBeDisabled()
  })
})

const report = { id: 'r1', number: '8D-1', status: 'approved', revision: 1 } as unknown as EightDDetail
const me = { id: 'u', email: 'ann@acme.test', first_name: 'Ann', last_name: '', must_change_password: false, email_verified: false, memberships: [] }

describe('share dialog', () => {
  it('sends the chosen options and shows the one-time link with a copy button', async () => {
    const fetchMock = stub(
      (url, init) => (url.endsWith('/share-links/') && init?.method === 'POST' ? respond({ id: 'l1', token: 'SECRET-TOKEN', url: 'x', revision_number: 1, revision_kind: 'approved', expires_at: '2030-01-01T00:00:00Z', has_password: true }, 201) : undefined),
      on('/revisions/', [{ id: 'v1', revision: 1, kind: 'approved', created_at: '2026-01-01T00:00:00Z' }]),
      (url) => (url.includes('csrf') ? respond({}) : undefined),
    )
    renderAt('/demo/eight-d/r1', '/:slug/eight-d/:id', <ShareDialog report={report} open onOpenChange={() => {}} />)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText(/their email/i), 'qa@globex.test')
    await user.type(screen.getByLabelText(/^password/i), 'Customer-Pass-1')
    await user.click(screen.getByRole('button', { name: /create link/i }))
    expect(await screen.findByDisplayValue(/\/s\/SECRET-TOKEN$/)).toBeInTheDocument()
    expect(screen.getByText(/can’t be shown again/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /copy link/i })).toBeInTheDocument()
    const post = fetchMock.mock.calls.find(([, i]) => i?.method === 'POST' && String(fetchMock.mock.calls[0]).length >= 0 && JSON.parse(String(i.body ?? '{}')).report)
    expect(JSON.parse(String(post![1]!.body))).toMatchObject({ report: 'r1', password: 'Customer-Pass-1', recipient_email: 'qa@globex.test', expires_in_days: 14, allow_download_pdf: true })
  })

  it('guides an unverified user to verify their email instead of failing silently', async () => {
    stub(
      (url, init) => (url.endsWith('/share-links/') && init?.method === 'POST' ? respond(err(403, 'email_not_verified', 'Verify your email address before sharing reports with customers.'), 403) : undefined),
      on('/revisions/', []), on('auth/me', me), on('csrf', {}),
    )
    renderAt('/demo/eight-d/r1', '/:slug/eight-d/:id', <ShareDialog report={report} open onOpenChange={() => {}} />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /create link/i }))
    expect(await screen.findByText('Verify your email first')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /send verification email/i })).toBeInTheDocument()
  })

  it('blocks a too-short password and an out-of-range expiry before calling the server', async () => {
    const fetchMock = stub(on('/revisions/', []))
    renderAt('/demo/eight-d/r1', '/:slug/eight-d/:id', <ShareDialog report={report} open onOpenChange={() => {}} />)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText(/^password/i), 'short')
    expect(screen.getByRole('button', { name: /create link/i })).toBeDisabled()
    await user.clear(screen.getByLabelText(/^password/i))
    await user.clear(screen.getByLabelText(/expires after/i))
    await user.type(screen.getByLabelText(/expires after/i), '120')
    expect(screen.getByRole('button', { name: /create link/i })).toBeDisabled()
    expect(fetchMock.mock.calls.some(([, i]) => i?.method === 'POST')).toBe(false)
  })
})

describe('notifications', () => {
  it('opens the right page for each kind of target', () => {
    expect(notificationPath({ target_type: 'complaint', target_id: 'c1' })).toBe('complaints/c1')
    expect(notificationPath({ target_type: 'eight_d_report', target_id: 'r1' })).toBe('eight-d/r1')
    expect(notificationPath({ target_type: 'task', target_id: 't1' })).toBe('tasks')
    expect(notificationPath({ target_type: '', target_id: null })).toBe('notifications')
  })

  it('shows the unread count on the bell and lists the latest items', async () => {
    stub(
      on('unread-count', { unread: 3 }),
      on('notifications/?', { count: 1, next: null, previous: null, results: [{ id: 'n1', type: 'task_assigned', title: 'New task: Check gauge', body: 'Ann assigned you a task.', target_type: 'task', target_id: 't1', target_label: '', actor_name: 'Ann', is_read: false, read_at: null, created_at: new Date().toISOString() }] }),
    )
    renderAt('/demo/dashboard', '/:slug/dashboard', <NotificationBell />)
    const bell = await screen.findByRole('button', { name: 'Notifications, 3 unread' })
    await userEvent.setup().click(bell)
    expect(await screen.findByText('New task: Check gauge')).toBeInTheDocument()
    expect(screen.getByText('Ann assigned you a task.')).toBeInTheDocument()
  })

  it('has no badge when everything is read', async () => {
    stub(on('unread-count', { unread: 0 }), on('notifications/?', { count: 0, next: null, previous: null, results: [] }))
    renderAt('/demo/dashboard', '/:slug/dashboard', <NotificationBell />)
    expect(await screen.findByRole('button', { name: 'Notifications' })).toBeInTheDocument()
  })
})

describe('reminder rules page', () => {
  const rules = [
    { key: 'task_due_soon', label: 'Task due in N days', mode: 'due_soon', enabled: true, days: 2 },
    { key: 'task_overdue', label: 'Task overdue, repeat every N days', mode: 'overdue', enabled: true, days: 1 },
  ]
  const asAdmin = on('auth/me', { ...me, memberships: [{ id: 'm', status: 'active', role: { id: 'r', name: 'Admin', system_key: 'company_admin' }, permissions: { 'notifications.configure': 'all' }, company: { id: 'c', name: 'Acme', slug: 'demo' } }] })

  it('saves a changed number of days', async () => {
    const fetchMock = stub(
      (url, init) => (url.includes('reminder-rules/task_due_soon') && init?.method === 'PATCH' ? respond({ ...rules[0], days: 5 }) : undefined),
      on('reminder-rules/', rules), asAdmin, on('csrf', {}),
    )
    renderAt('/demo/settings/reminders', '/:slug/settings/reminders', <ReminderRulesPage />)
    const user = userEvent.setup()
    const input = await screen.findByLabelText('Days for Task due in N days')
    const save = screen.getAllByRole('button', { name: 'Save' })[0]
    expect(save).toBeDisabled() // nothing changed yet
    await user.clear(input)
    await user.type(input, '5')
    await user.click(save)
    await waitFor(() => expect(fetchMock.mock.calls.some(([u, i]) => String(u).includes('task_due_soon') && i?.method === 'PATCH' && JSON.parse(String(i.body)).days === 5)).toBe(true))
  })

  it('rejects out-of-range days locally', async () => {
    stub(on('reminder-rules/', rules), asAdmin)
    renderAt('/demo/settings/reminders', '/:slug/settings/reminders', <ReminderRulesPage />)
    const user = userEvent.setup()
    const input = await screen.findByLabelText('Days for Task due in N days')
    await user.clear(input)
    await user.type(input, '99')
    expect(await screen.findByText('Use a whole number from 1 to 60.')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Save' })[0]).toBeDisabled()
  })

  it('shows a no-access message without the permission', async () => {
    stub(on('auth/me', { ...me, memberships: [{ id: 'm', status: 'active', role: { id: 'r', name: 'Viewer', system_key: 'viewer' }, permissions: {}, company: { id: 'c', name: 'Acme', slug: 'demo' } }] }))
    renderAt('/demo/settings/reminders', '/:slug/settings/reminders', <ReminderRulesPage />)
    expect(await screen.findByText('You don’t have access to this page')).toBeInTheDocument()
  })
})

describe('forgot password', () => {
  it('always shows the same confirmation, whatever the address', async () => {
    stub((url, init) => (url.includes('password-reset') && init?.method === 'POST' ? respond({ detail: 'ok' }) : undefined), on('csrf', {}))
    renderAt('/forgot-password', '/forgot-password', <ForgotPasswordPage />)
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Email'), 'nobody@example.com')
    await user.click(screen.getByRole('button', { name: 'Send reset link' }))
    expect(await screen.findByText('Check your inbox')).toBeInTheDocument()
  })

  it('tells the user when they are being rate limited', async () => {
    stub((url, init) => (url.includes('password-reset') && init?.method === 'POST' ? respond(err(429, 'throttled', 'Request was throttled.'), 429) : undefined), on('csrf', {}))
    renderAt('/forgot-password', '/forgot-password', <ForgotPasswordPage />)
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Email'), 'a@example.com')
    await user.click(screen.getByRole('button', { name: 'Send reset link' }))
    expect(await screen.findByText(/too many requests/i)).toBeInTheDocument()
  })
})
