import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RegisterPage } from './AuthPages'
import { SocialButtons, SocialErrorNotice } from './Social'

const respond = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
type Handler = (url: string) => Promise<Response> | undefined
function stub(...handlers: Handler[]) {
  const fn = vi.fn((url: string) => {
    for (const h of handlers) { const r = h(String(url)); if (r) return r }
    return respond({ code: 'not_found', message: `No stub for ${url}` }, 404)
  })
  vi.stubGlobal('fetch', fn)
  return fn
}
const providers = (p: { google?: boolean }): Handler => (url) => (url.includes('social/providers') ? respond({ google: false, ...p }) : undefined)
const wrap = (ui: React.ReactNode, at = '/') => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter></QueryClientProvider>

afterEach(() => vi.unstubAllGlobals())

describe('SocialButtons', () => {
  it('renders nothing when no provider is configured', async () => {
    const f = stub(providers({}))
    const { container } = render(wrap(<SocialButtons intent="login" />))
    await waitFor(() => expect(f).toHaveBeenCalled())
    await new Promise((r) => setTimeout(r, 20))
    expect(container).toBeEmptyDOMElement()
  })

  it('offers Google when it is configured', async () => {
    stub(providers({ google: true }))
    render(wrap(<SocialButtons intent="login" />))
    expect(await screen.findByRole('button', { name: /Continue with Google/ })).toBeInTheDocument()
  })

  it('sends the browser to the provider URL the server returns, with the intent and extras', async () => {
    document.cookie = 'csrftoken=t'
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })
    const f = stub(providers({ google: true }), (url) => (url.includes('/google/start/') ? respond({ url: 'https://accounts.google.com/o/oauth2/v2/auth?x=1' }) : undefined))
    render(wrap(<SocialButtons intent="invite" params={{ token: 'tok123' }} />))
    await userEvent.setup().click(await screen.findByRole('button', { name: /Continue with Google/ }))
    await waitFor(() => expect(assign).toHaveBeenCalledWith('https://accounts.google.com/o/oauth2/v2/auth?x=1'))
    const start = String(f.mock.calls.find(([u]) => String(u).includes('/start/'))![0])
    expect(start).toContain('/api/v1/auth/social/google/start/')
    expect(start).toContain('intent=invite')
    expect(start).toContain('token=tok123')
  })

  it('does not leave the page when the form guard says the fields are not ready', async () => {
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })
    const f = stub(providers({ google: true }))
    render(wrap(<SocialButtons intent="register" beforeStart={() => false} />))
    await userEvent.setup().click(await screen.findByRole('button', { name: /Sign up with Google/ }))
    await new Promise((r) => setTimeout(r, 20))
    expect(assign).not.toHaveBeenCalled()
    expect(f.mock.calls.some(([u]) => String(u).includes('/start/'))).toBe(false)
  })

  it('shows the server message when the start request is refused', async () => {
    stub(providers({ google: true }), (url) => (url.includes('/start/') ? respond({ code: 'validation_error', message: 'This workspace name is taken.' }, 400) : undefined))
    render(wrap(<SocialButtons intent="register" params={{ company_name: 'A', company_slug: 'taken' }} />))
    await userEvent.setup().click(await screen.findByRole('button', { name: /Sign up with Google/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This workspace name is taken.')
  })
})

describe('SocialErrorNotice', () => {
  it('explains a known error code', () => {
    render(wrap(<SocialErrorNotice />, '/login?social_error=no_account'))
    expect(screen.getByRole('alert')).toHaveTextContent('No account uses that email')
  })
  it('falls back to a generic message for an unknown code, and is silent without one', () => {
    const { unmount } = render(wrap(<SocialErrorNotice />, '/login?social_error=weird'))
    expect(screen.getByRole('alert')).toHaveTextContent('failed. Please try again')
    unmount()
    render(wrap(<SocialErrorNotice />, '/login'))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})

describe('register page', () => {
  it('keeps a social sign-up on the page until the company name and workspace are valid', async () => {
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })
    const f = stub(providers({ google: true }), (url) => (url.includes('auth/me') ? respond({ message: 'no' }, 403) : undefined))
    render(wrap(<RegisterPage />, '/register'))
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /Sign up with Google/ }))
    expect(await screen.findByText('3-40 lowercase letters, digits or hyphens')).toBeInTheDocument()
    expect(assign).not.toHaveBeenCalled()
    expect(f.mock.calls.some(([u]) => String(u).includes('/start/'))).toBe(false)
  })
})
